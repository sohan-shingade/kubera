"""paper.engine — paper trading forward-sim engine (KUBERA_V2_DESIGN.md §4).

SCOPE (docs/PHASE2_EXIT.md E8, 2026-06-13 decision)
---------------------------------------------------
Paper trading is a **deterministic forward-sim** behind a `PaperFillSource`
seam. Real HL testnet order placement was deferred to Phase 3 and has now
landed here as TestnetFillSource (P3-TFS, board #11; still gated on the
operator mainnet deposit for the faucet, D-7). The sim buffer is honestly
labeled as sim, never faked as testnet.

  - PaperFillSource (ABC): the seam. `simulate()` turns target weights into a
    per-bar fill/PnL/equity result.
  - SimFillSource: forward-simulates fills against a `market_data` feed
    (close + funding frames) using the **Phase-1 cost+funding model reused
    verbatim from gauntlet/engine.py** — there is NO duplicated cost math here,
    so the paper result reconciles with the gauntlet backtest to 1e-9 (same
    code path, same fee_schedule fee, no drift).
  - TestnetFillSource: the Phase-3 real-venue source (P3-TFS, board #11) —
    places REAL orders on HL testnet through execution.order_machine +
    execution.hl_client, config-gated on operator credentials. Swapped in
    behind the same seam with no loop rewrite.

run_paper_tick runs the forward-sim loop for one strategy:
    signal (target weights) -> SimFillSource.simulate (fills paying
    fee_schedule for the declared execution_style + hourly funding from the
    feed) -> positions -> equity/PnL, persisted to paper_fills /
    paper_positions / paper_equity.

The §4 ramp gate (`ramp_signoff_eligible`), the paper-to-live consistency
check (`consistency_check`), and the L2-monitor feed (`feed_l2_monitors`,
which REUSES risk/monitors.py — rolling Sharpe 30/60/90d, DrawdownTracker,
funding exposure — not reimplemented) are pure, table-driven helpers.

Thresholds (fees) come from the fee_schedule table; the ramp/consistency
thresholds are the §4 design constants documented inline. No connection here
is opened against firm/ledger.db; tests pass temp connections.
"""
from __future__ import annotations

import abc
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

import pandas as pd

from gauntlet import costs, engine
from risk import monitors

# Paper-to-live consistency thresholds (KUBERA_V2_DESIGN.md §4 table).
SLIPPAGE_MAX_RATIO = 2.0       # slippage within 2x assumed costs
FILL_RATE_MIN = 0.95          # > 95% of intended trades
FUNDING_DRAG_MAX_PCT = 1.0    # within 1% of modeled
LATENCY_MAX_S = 5.0           # within 5s of signal

# §4 Capital Ramp gate (paper -> live signoff eligibility).
RAMP_MIN_DAYS = 30
RAMP_MIN_TRADES = 30
RAMP_MIN_SHARPE = 0.8


# ---------------------------------------------------------------------------
# Fill-source seam
# ---------------------------------------------------------------------------

class PaperFillSource(abc.ABC):
    """Seam between the paper loop and the fill mechanism (§4).

    `simulate` turns a frame of target portfolio weights into a per-bar
    result (net/gross returns, equity, fills, positions). SimFillSource
    forward-sims; TestnetFillSource hits the real testnet.
    """

    @abc.abstractmethod
    def simulate(
        self,
        positions: pd.DataFrame,
        *,
        conn,
        execution_style: str,
        as_of: str | None = None,
    ) -> "PaperSimResult":
        raise NotImplementedError


@dataclass(frozen=True)
class PaperSimResult:
    """Per-bar forward-sim output for one strategy run.

    Mirrors gauntlet.engine.BacktestResult fields plus the per-coin held
    weights at the final bar (for position persistence). By construction the
    return/equity/fee/funding series are byte-for-byte the gauntlet result.
    """

    net_returns: pd.Series
    gross_returns: pd.Series
    equity_curve: pd.Series
    final_weights: pd.Series  # index = coin, signed target weight at last bar
    n_trades: int
    turnover: float
    total_fees: float
    total_funding: float
    annualized_cost_drag: float
    max_drawdown: float
    sharpe: float
    # Per-bar signed funding PnL (fraction of NAV), sum == total_funding.
    # Carried through from the gauntlet result so run_paper_tick can persist
    # the REAL funding cash flows and the L2 funding-bleed monitor reads those
    # — not total equity deltas. Defaulted so existing constructions stay valid.
    funding_returns: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))


class SimFillSource(PaperFillSource):
    """Forward-simulates fills against a market_data feed using the Phase-1
    cost+funding model (gauntlet.engine.run_backtest reused verbatim).

    closes/funding are the wide frames from gauntlet.engine.load_closes /
    load_funding (the feed should be opened mode=ro by the caller in any
    test that touches firm/market_data.db). The fee component is resolved
    from the fee_schedule table for the declared execution_style — no
    hardcoded bps.
    """

    def __init__(
        self,
        *,
        closes: pd.DataFrame,
        funding: pd.DataFrame | None = None,
        half_spread_bps=0.0,
        impact_bps=0.0,
    ):
        self._closes = closes
        self._funding = funding
        self._half_spread_bps = half_spread_bps
        self._impact_bps = impact_bps

    def simulate(
        self,
        positions: pd.DataFrame,
        *,
        conn,
        execution_style: str,
        as_of: str | None = None,
    ) -> PaperSimResult:
        fee_bps = costs.resolve_fee_bps(
            conn, execution_style=execution_style, as_of=as_of)
        bt = engine.run_backtest(
            positions,
            self._closes,
            funding=self._funding,
            fee_bps=fee_bps,
            half_spread_bps=self._half_spread_bps,
            impact_bps=self._impact_bps,
        )
        # Final held weights: targets ffill'd onto the close grid, last bar.
        coins = list(self._closes.columns)
        targets = (
            positions.reindex(index=self._closes.index, columns=coins)
            .ffill()
            .fillna(0.0)
            .astype(float)
        )
        final_weights = targets.iloc[-1]
        return PaperSimResult(
            net_returns=bt.net_returns,
            gross_returns=bt.gross_returns,
            equity_curve=bt.equity_curve,
            final_weights=final_weights,
            n_trades=bt.n_trades,
            turnover=bt.turnover,
            total_fees=bt.total_fees,
            total_funding=bt.total_funding,
            annualized_cost_drag=bt.annualized_cost_drag,
            max_drawdown=bt.max_drawdown,
            sharpe=bt.sharpe,
            funding_returns=bt.funding_returns,
        )


class TestnetCredentialsMissing(RuntimeError):
    """No operator testnet credentials — TestnetFillSource refuses to
    construct. The paper loop stays on SimFillSource (honestly labeled sim);
    testnet is NEVER silently faked (PHASE2_EXIT scope decision)."""


# The secret name is shared with orchestrator/secrets.py REQUIRED_SECRETS —
# one credential, one source of truth.
TESTNET_PRIVATE_KEY_ENV = "HL_AGENT_PRIVATE_KEY"

# §4 fill-model: a taker order is an IOC *marketable limit* that crosses the
# real book — the venue's book decides the fill price (never mark/oracle);
# this buffer only caps how far past the reference price we may cross.
TAKER_CROSS_BUFFER = 0.005

# Below this |delta| notional a rebalance is skipped (mirrors
# risk/sizing.py round_to_executable's min_order_notional default).
MIN_ORDER_NOTIONAL_USD = 10.0


class TestnetFillSource(PaperFillSource):
    """Real HL TESTNET order placement behind the PaperFillSource seam
    (PHASE3_EXIT.md E10, board #11; design §4 "Paper Trading = Testnet API").

    Routes every paper rebalance through the REAL execution stack:
    execution.order_machine.OrderMachine (cloid persisted before send, full
    §2b lifecycle, rule-3 rejection taxonomy) over execution.hl_client
    .HLClient against the HL testnet — real order lifecycle, real
    rejections, real rate-limit semantics (execution/ratelimit.py budget is
    spent per order), zero capital.

    Config gate: construction requires an operator testnet credential
    (`private_key` arg or the HL_AGENT_PRIVATE_KEY env/`env` entry — the
    same secret orchestrator/secrets.py loads). Missing -> raises
    TestnetCredentialsMissing so the loop stays on SimFillSource; a mainnet
    base_url is refused outright (paper trading is zero-capital by
    definition). Prerequisite (operator, not code): the testnet faucet
    needs a mainnet micro-deposit first (impl-plan D-7).

    §4 fill semantics — delegated to the real venue, per the fill-model
    table: market/taker = IOC marketable limit crossing the live book
    (fills at real best bid/ask, never at mark/oracle — TAKER_CROSS_BUFFER
    only caps the cross); limit/maker = resting GTC that fills only when
    the book actually trades through the level (real queue, no
    queue-position credit needed — the venue IS the model). Fees are the
    venue's real charges (superseding the fee_schedule *model* the sim
    source applies); funding accrues venue-side into account value.

    simulate() semantics per tick: take the LAST row of `positions` (the
    current desired book), diff it against the venue's live position truth
    (execution.reconciler.exchange_position_sizes — exchange truth, never
    ledger belief), place one order per material delta, then snapshot venue
    account value. Returns a SINGLE-BAR PaperSimResult: equity_curve is the
    venue's accountValue / capital_usd (venue truth in USD once
    run_paper_tick multiplies capital back in), so `capital_usd` should be
    the sub-account's initial testnet funding. Longitudinal metrics (Sharpe,
    drawdown, funding bleed) are computed downstream by feed_l2_monitors
    from the ACCUMULATED paper_equity rows — a one-tick snapshot honestly
    reports 0.0 for them rather than fabricating statistics. Real fills are
    persisted to paper_fills with is_mock=0 and the venue's fill price *by
    this source*; on a single-bar grid run_paper_tick's own delta-based
    fill/position persistence is structurally a no-op (held weights shift
    to zero), so nothing is double-written. A strategy paused (e.g. by the
    reconciler halt) places nothing — snapshot only.
    """

    def __init__(
        self,
        *,
        strategy_id: str,
        capital_usd: float,
        price_lookup=None,
        sub_account: str | None = None,
        private_key: str | None = None,
        base_url: str | None = None,
        env=None,
    ):
        source_env = os.environ if env is None else env
        key = private_key or source_env.get(TESTNET_PRIVATE_KEY_ENV)
        if not key:
            raise TestnetCredentialsMissing(
                f"TestnetFillSource needs an operator testnet credential: "
                f"pass private_key= or set {TESTNET_PRIVATE_KEY_ENV} "
                f"(see orchestrator/secrets.py; the faucet needs a mainnet "
                f"micro-deposit first, impl-plan D-7). Without it the paper "
                f"loop stays on SimFillSource — testnet is never faked."
            )

        # Heavy SDK imports stay local: the sim path must not pay them.
        from hyperliquid.utils.constants import TESTNET_API_URL
        from execution.hl_client import HLClient

        if base_url is None:
            base_url = TESTNET_API_URL
        if base_url != TESTNET_API_URL:
            raise ValueError(
                f"TestnetFillSource trades HL testnet ONLY (got base_url="
                f"{base_url!r}). Paper trading is zero-capital; mainnet "
                f"placement is Phase 5's human-gated live path."
            )

        if price_lookup is None:
            from execution.risk_wiring import _market_data_price_lookup
            price_lookup = _market_data_price_lookup

        self._strategy_id = strategy_id
        self._capital_usd = float(capital_usd)
        self._price_lookup = price_lookup
        self._sub_account = sub_account
        self._client = HLClient(key, base_url, account_address=sub_account)
        self._seq = 0  # intra-ms intent_seq disambiguator (deadman precedent)

    def simulate(
        self,
        positions: pd.DataFrame,
        *,
        conn,
        execution_style: str,
        as_of: str | None = None,
    ) -> PaperSimResult:
        from execution import ratelimit as _ratelimit
        from execution import reconciler as _reconciler
        from execution.order_machine import OrderMachine

        if as_of is not None:
            dt = datetime.fromisoformat(as_of)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.now(timezone.utc)
        t_ms = int(dt.timestamp() * 1000)

        account = self._sub_account or self._client.address

        # Reconciler-halted (or operator-paused) strategies place nothing —
        # the same stage='paused' gate `kub strategy pause` uses.
        stage_row = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?",
            (self._strategy_id,),
        ).fetchone()
        paused = stage_row is not None and stage_row["stage"] == "paused"

        coins = [str(c) for c in positions.columns]
        if len(positions) > 0:
            last = positions.ffill().iloc[-1].fillna(0.0)
            weights = {c: float(last[c]) for c in coins}
        else:
            weights = {c: 0.0 for c in coins}

        n_trades = 0
        total_fees = 0.0
        turnover_usd = 0.0

        if not paused:
            machine = OrderMachine(conn, self._client)
            rate_limit = _ratelimit.RateLimitManager(conn)
            current = _reconciler.exchange_position_sizes(
                self._client, account)

            placed: list[dict] = []
            for coin in sorted(set(coins) | set(current)):
                price = float(self._price_lookup(coin))
                target_sz = (
                    weights.get(coin, 0.0) * self._capital_usd / price)
                delta = target_sz - current.get(coin, 0.0)
                if abs(delta) * price < MIN_ORDER_NOTIONAL_USD:
                    continue
                is_buy = delta > 0
                if execution_style == "maker":
                    # §4: resting limit — fills only when the book trades
                    # through the level.
                    order_type, limit_px = "limit", price
                else:
                    # §4: market = IOC marketable limit crossing the book.
                    order_type = "market"
                    limit_px = price * (
                        1 + TAKER_CROSS_BUFFER if is_buy
                        else 1 - TAKER_CROSS_BUFFER)
                # Normal order flow spends the TRADING budget (never the
                # breaker/deadman cancel reserve).
                rate_limit.spend(account)
                self._seq += 1
                placed.append(machine.place_order(
                    strategy_id=self._strategy_id,
                    intent_seq=t_ms * 1000 + self._seq,
                    market=coin,
                    side="buy" if is_buy else "sell",
                    order_type=order_type,
                    size=abs(delta),
                    limit_px=limit_px,
                ))

            # Persist REAL fills (venue price, is_mock=0) + earn volume.
            ts_iso = _ms_to_iso(t_ms)
            for row in placed:
                filled_sz = float(row.get("filled_size") or 0.0)
                if row.get("state") not in ("filled", "partial") \
                        or filled_sz <= 0:
                    continue
                px = float(row.get("avg_fill_px") or 0.0)
                notional = filled_sz * px
                conn.execute(
                    "INSERT INTO paper_fills (strategy_id, instrument, "
                    "side, size, fill_price, filled_at, "
                    "pnl_contribution_usd, is_mock) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                    (self._strategy_id, row["market"], row["side"],
                     notional, px, ts_iso, 0.0),
                )
                n_trades += 1
                total_fees += float(row.get("fees_paid") or 0.0)
                turnover_usd += notional
                rate_limit.record_volume(account, notional)

            # Venue-truth positions after placement -> paper_positions
            # (signed USD notional, matching the sim source's convention).
            now_iso = _utcnow_iso()
            for coin, sz in _reconciler.exchange_position_sizes(
                    self._client, account).items():
                conn.execute(
                    "INSERT OR REPLACE INTO paper_positions "
                    "(strategy_id, instrument, size, avg_price, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (self._strategy_id, coin,
                     sz * float(self._price_lookup(coin)), 0.0, now_iso),
                )

        # Venue-truth equity snapshot (info query — non-trading budget).
        state = self._client.user_state(account) or {}
        try:
            account_value = float(
                (state.get("marginSummary") or {})["accountValue"])
        except (KeyError, TypeError, ValueError):
            raise RuntimeError(
                "TestnetFillSource: venue user_state carried no readable "
                "marginSummary.accountValue — refusing to fabricate an "
                "equity number for the paper record."
            )

        index = pd.Index([t_ms])
        zero = pd.Series([0.0], index=index)
        result = PaperSimResult(
            net_returns=zero,
            gross_returns=zero.copy(),
            equity_curve=pd.Series(
                [account_value / self._capital_usd], index=index),
            final_weights=pd.Series(weights, dtype=float),
            n_trades=n_trades,
            turnover=turnover_usd / self._capital_usd,
            total_fees=total_fees,
            total_funding=0.0,  # accrues venue-side into accountValue
            annualized_cost_drag=0.0,
            max_drawdown=0.0,   # longitudinal: feed_l2_monitors owns it
            sharpe=0.0,         # longitudinal: feed_l2_monitors owns it
            funding_returns=zero.copy(),
        )
        conn.commit()
        return result


# ---------------------------------------------------------------------------
# Forward-sim loop + persistence
# ---------------------------------------------------------------------------

def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ms_to_iso(ms) -> str:
    return datetime.fromtimestamp(int(ms) / 1000.0, tz=timezone.utc).isoformat()


def run_paper_tick(
    conn,
    *,
    strategy_id: str,
    positions: pd.DataFrame,
    fill_source: PaperFillSource,
    execution_style: str,
    initial_capital_usd: float,
    as_of: str | None = None,
) -> PaperSimResult:
    """Run one paper forward-sim pass for `strategy_id` and persist results.

    signal (target weights) -> fills (fee_schedule fee + hourly funding via the
    fill source) -> positions -> equity/PnL, written to paper_fills /
    paper_positions / paper_equity. Returns the PaperSimResult.

    One paper_fills row is written per signal bar per coin where the held
    weight changes (a rebalance trade); fill notional = |Δweight| * capital.
    paper_equity carries equity in USD (curve * initial capital). The caller
    owns the connection (a temp ledger in tests, never firm/ledger.db).
    """
    result = fill_source.simulate(
        positions, conn=conn, execution_style=execution_style, as_of=as_of)

    coins = list(result.final_weights.index)
    grid = list(result.net_returns.index)

    # Targets on the close grid, effective NEXT bar (no lookahead), matching
    # the gauntlet held convention so persisted fills line up with PnL.
    full_index = pd.Index(grid)
    targets = (
        positions.reindex(index=full_index, columns=coins)
        .ffill()
        .fillna(0.0)
        .astype(float)
    )
    held = targets.shift(1).fillna(0.0)
    # NaN CLOSE CONVENTION (gauntlet.engine): a coin never observed yet holds
    # zero weight, so the trade/cost is charged at the FIRST listed bar. Apply
    # the SAME observed-mask the gauntlet uses before diffing, so persisted
    # fills are booked only where the gauntlet actually charges cost (and a real
    # price exists) — never at a pre-listing NaN bar (audit trail must agree
    # with the reconciled PnL it explains).
    closes = getattr(fill_source, "_closes", None)
    if closes is not None:
        observed = closes.ffill().reindex(
            index=full_index, columns=coins).notna()
        held = held.where(observed, 0.0)
    deltas = held.diff()
    if len(held) > 0:
        deltas.iloc[0] = held.iloc[0]

    # Persist fills: one row per (bar, coin) with a nonzero weight change.
    for t in grid:
        for coin in coins:
            dw = float(deltas.loc[t, coin])
            if dw == 0.0:
                continue
            side = "buy" if dw > 0 else "sell"
            notional = abs(dw) * initial_capital_usd
            conn.execute(
                "INSERT INTO paper_fills (strategy_id, instrument, side, size, "
                "fill_price, filled_at, pnl_contribution_usd, is_mock) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                (strategy_id, coin, side, notional, 0.0, _ms_to_iso(t), 0.0),
            )

    # Persist per-bar equity (USD). pnl = equity - capital at each bar.
    # funding = the REAL signed per-bar funding cash flow (USD), kept separate
    # from total equity deltas so feed_l2_monitors can feed the funding-bleed
    # monitor the actual funding flows (not price PnL + funding - costs).
    equity_usd = result.equity_curve * initial_capital_usd
    funding_usd = (
        result.funding_returns.reindex(equity_usd.index).fillna(0.0)
        * initial_capital_usd
    )
    for t, eq in equity_usd.items():
        conn.execute(
            "INSERT OR REPLACE INTO paper_equity "
            "(strategy_id, t, equity, pnl, funding) VALUES (?, ?, ?, ?, ?)",
            (strategy_id, _ms_to_iso(t), float(eq),
             float(eq) - initial_capital_usd, float(funding_usd.loc[t])),
        )

    # Persist final positions (one row per coin with a nonzero held weight).
    last_held = held.iloc[-1] if len(held) > 0 else result.final_weights
    now = _utcnow_iso()
    for coin in coins:
        size = float(last_held.get(coin, 0.0)) * initial_capital_usd
        if size == 0.0:
            continue
        conn.execute(
            "INSERT OR REPLACE INTO paper_positions "
            "(strategy_id, instrument, size, avg_price, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (strategy_id, coin, size, 0.0, now),
        )

    conn.commit()
    return result


# ---------------------------------------------------------------------------
# §4 Capital Ramp gate (paper -> live signoff eligibility)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RampGate:
    """Result of the §4 paper ramp gate. `eligible` is signoff-ELIGIBLE, NOT
    auto-promotion — the human signoff gate (kub strategy signoff) is separate."""

    eligible: bool
    days_ok: bool
    trades_ok: bool
    sharpe_ok: bool


def ramp_signoff_eligible(
    *, days: float, n_trades: int, paper_sharpe: float
) -> RampGate:
    """§4 Capital Ramp: signoff-eligible iff 30 days AND 30+ trades AND
    paper Sharpe > 0.8 (strictly). Returns a RampGate breaking out each
    condition. This flag NEVER auto-promotes; it only marks eligibility for
    the human signoff gate."""
    days_ok = days >= RAMP_MIN_DAYS
    trades_ok = n_trades >= RAMP_MIN_TRADES
    sharpe_ok = paper_sharpe > RAMP_MIN_SHARPE
    return RampGate(
        eligible=days_ok and trades_ok and sharpe_ok,
        days_ok=days_ok,
        trades_ok=trades_ok,
        sharpe_ok=sharpe_ok,
    )


# ---------------------------------------------------------------------------
# Paper-to-live consistency check (§4)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ConsistencyCheck:
    """Paper-to-live consistency check (§4 table). In sim these are trivially
    satisfied, but the computation + thresholds exist for the Phase-3 swap."""

    passed: bool
    slippage_ok: bool
    fill_rate_ok: bool
    funding_ok: bool
    latency_ok: bool


def consistency_check(
    *,
    slippage_ratio: float,
    fill_rate: float,
    funding_drag_pct: float,
    latency_s: float,
) -> ConsistencyCheck:
    """§4 Paper-to-Live Consistency Check.

      - slippage vs model within 2x (3x = strategy too optimistic)
      - fill rate > 95% of intended trades
      - funding drag within 1% of modeled
      - order latency within 5s of signal
    """
    slippage_ok = slippage_ratio <= SLIPPAGE_MAX_RATIO
    fill_rate_ok = fill_rate > FILL_RATE_MIN
    funding_ok = abs(funding_drag_pct) <= FUNDING_DRAG_MAX_PCT
    latency_ok = latency_s <= LATENCY_MAX_S
    return ConsistencyCheck(
        passed=slippage_ok and fill_rate_ok and funding_ok and latency_ok,
        slippage_ok=slippage_ok,
        fill_rate_ok=fill_rate_ok,
        funding_ok=funding_ok,
        latency_ok=latency_ok,
    )


# ---------------------------------------------------------------------------
# Risk Engine L2 monitor feed (REUSE risk/monitors.py — not reimplemented)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class L2MonitorSnapshot:
    """What the paper engine feeds into the Risk Engine L2 monitors."""

    rolling_sharpe: dict
    drawdown_breached: bool
    funding_pct: float
    funding_breached: bool


def feed_l2_monitors(
    conn,
    *,
    strategy_id: str,
    start_ts,
) -> L2MonitorSnapshot:
    """Feed the persisted paper equity/funding into the L2 monitors.

    REUSES risk.monitors: rolling_sharpe (30/60/90d), DrawdownTracker (writes
    drawdown_tracker), funding_exposure. `start_ts` is the epoch-ms label of
    the first equity bar (anchors the DatetimeIndex used by rolling_sharpe).
    """
    rows = conn.execute(
        "SELECT t, equity, pnl, funding FROM paper_equity WHERE strategy_id = ? "
        "ORDER BY t ASC",
        (strategy_id,),
    ).fetchall()
    if not rows:
        raise ValueError(f"no paper_equity rows for {strategy_id!r}")

    equity = [float(r["equity"]) for r in rows]
    ts = [datetime.fromisoformat(r["t"]) for r in rows]
    eq_series = pd.Series(equity, index=pd.DatetimeIndex(ts))

    # Window funding flows to the current calendar month only (matching the
    # funding_exposure contract: "hourly signed funding cash flows for the
    # CURRENT MONTH" and the funding_bleed_monthly seeded threshold semantics).
    # Without this filter, a multi-month paper run accumulates a multi-month
    # cumulative bleed and falsely breaches the per-MONTH limit.
    latest_ts = ts[-1]
    funding_flows = [
        float(r["funding"] or 0.0)
        for r, t in zip(rows, ts)
        if t.year == latest_ts.year and t.month == latest_ts.month
    ]

    # Per-bar returns from the equity curve for the rolling Sharpe.
    ret = eq_series.pct_change().dropna()
    sharpes = monitors.rolling_sharpe(ret)

    # DrawdownTracker (persists drawdown_tracker) on the latest equity.
    dd_tracker = monitors.DrawdownTracker(conn)
    dd_breached = False
    for eq in equity:
        dd_breached = dd_tracker.update(strategy_id, eq)

    # Funding exposure over the run. Feed the monitor the REAL signed per-bar
    # funding cash flows persisted by run_paper_tick (paper_equity.funding) —
    # NOT total equity deltas (price PnL + funding - costs), which would report
    # the wrong sign and magnitude and structurally blind the funding-bleed
    # control. funding_exposure compares the cumulative bleed vs NAV against the
    # seeded funding_bleed_monthly limit.
    nav = equity[-1]
    funding_pct, funding_breached = monitors.funding_exposure(
        funding_flows, nav, conn)

    conn.commit()
    return L2MonitorSnapshot(
        rolling_sharpe=sharpes,
        drawdown_breached=dd_breached,
        funding_pct=funding_pct,
        funding_breached=funding_breached,
    )
