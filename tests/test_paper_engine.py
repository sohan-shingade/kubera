"""E8 — paper trading forward-sim engine (KUBERA_V2_DESIGN.md §4).

RED-first per CLAUDE.md bug loop. Feature groups:

(a) RECONCILIATION (the critical test): on a shared synthetic fixture the
    paper engine's net PnL / equity reconciles with gauntlet/engine.py's
    backtest to 1e-9 — same cost+funding model, no drift. The SimFillSource
    forward-sims fills against a market_data feed using the Phase-1 cost model
    reused verbatim from gauntlet (NO duplicated cost math).

(b) Fill source seam: PaperFillSource ABC; SimFillSource forward-sims;
    TestnetFillSource is a Phase-3 stub raising NotImplementedError with a
    clear message.

(c) Persistence: run_paper_tick writes paper_fills / paper_positions /
    paper_equity for a paper strategy. Fees come from the fee_schedule table
    for the declared execution_style (no hardcoded bps). market_data feed is
    opened mode=ro in the real-feed smoke; synthetic feed otherwise.

(d) Ramp gate (§4 Capital Ramp): signoff-eligible flips ONLY at
    >=30 days AND >=30 trades AND paper Sharpe > 0.8. Not auto-promotion.

(e) Paper-to-live consistency check (§4): slippage <=2x, fill-rate >95%,
    funding drag <=1%, latency <=5s — trivially satisfied in sim, but the
    computation + thresholds must exist.

(f) Feeds Risk Engine L2 monitors (risk/monitors.py reused, not reimplemented):
    rolling Sharpe 30/60/90d, DrawdownTracker, funding exposure.

All writes go to temp DBs (tmp_path). firm/ledger.db is NEVER written.
firm/market_data.db, if opened, is mode=ro only.
"""
from __future__ import annotations

import importlib
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gauntlet import costs, engine
from paper import engine as paper_engine

REAL_MARKET_DB = Path(__file__).parent.parent / "firm" / "market_data.db"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def seeded_ledger(tmp_path, monkeypatch):
    """Temp ledger with migrations + seed_defaults (real fee_schedule rows)."""
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


def _strategy_row(conn: sqlite3.Connection, strategy_id: str) -> None:
    """Insert a minimal signals + strategies row so paper_fills FK is valid.

    Raw sqlite3.connect leaves foreign_keys OFF, but we still insert a real
    parent signals row so the schema is exercised honestly.
    """
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status) VALUES (?, 'researcher_x', "
        "'2026-01-01T00:00:00Z', 'crypto', '/tmp/x.py', 'submitted')",
        (f"sig_{strategy_id}",),
    )
    conn.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, created_at, "
        "artifact_path, stage, strategy_name, initial_capital_usd) "
        "VALUES (?, ?, '2026-01-01T00:00:00Z', '/tmp/x.py', 'paper_trading', "
        "'paper strat', 10000) ",
        (strategy_id, f"sig_{strategy_id}"),
    )
    conn.commit()


def hours(n: int) -> pd.Index:
    start = 1753956000000
    return pd.Index([start + i * 3_600_000 for i in range(n)], name="t_open")


def shared_fixture(seed: int = 11, n: int = 240, coins=("BTC", "ETH", "SOL")):
    """Multi-coin fixture with sign flips, sparse signals, funding."""
    rng = np.random.default_rng(seed)
    idx = hours(n)
    closes = pd.DataFrame(
        100.0 * np.exp(np.cumsum(rng.normal(0, 0.01, size=(n, len(coins))), axis=0)),
        index=idx, columns=list(coins),
    )
    sig_idx = idx[::6]
    positions = pd.DataFrame(
        rng.choice([-1.0, -0.5, 0.0, 0.5, 1.0], size=(len(sig_idx), len(coins))) * 0.3,
        index=sig_idx, columns=list(coins),
    )
    funding = pd.DataFrame(
        rng.normal(1e-5, 3e-5, size=(n, len(coins))), index=idx, columns=list(coins),
    )
    return positions, closes, funding


# ---------------------------------------------------------------------------
# (a) RECONCILIATION — the critical test
# ---------------------------------------------------------------------------

def test_sim_reconciles_with_gauntlet_backtest_to_1e9(seeded_ledger):
    """Paper engine net/equity == gauntlet backtest to 1e-9 (no drift)."""
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    fee_bps = costs.resolve_fee_bps(conn, execution_style="taker")
    positions, closes, funding = shared_fixture()

    bt = engine.run_backtest(positions, closes, funding=funding, fee_bps=fee_bps)

    src = paper_engine.SimFillSource(closes=closes, funding=funding)
    sim = src.simulate(positions, conn=conn, execution_style="taker")

    np.testing.assert_allclose(
        sim.net_returns.to_numpy(), bt.net_returns.to_numpy(), rtol=0, atol=1e-9)
    np.testing.assert_allclose(
        sim.equity_curve.to_numpy(), bt.equity_curve.to_numpy(), rtol=0, atol=1e-9)
    assert sim.total_funding == pytest.approx(bt.total_funding, abs=1e-9)
    assert sim.total_fees == pytest.approx(bt.total_fees, abs=1e-9)
    conn.close()


def test_sim_uses_fee_schedule_not_hardcoded(seeded_ledger):
    """Changing the fee_schedule row changes sim fees (table-driven)."""
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    positions, closes, funding = shared_fixture()
    src = paper_engine.SimFillSource(closes=closes, funding=funding)
    base = src.simulate(positions, conn=conn, execution_style="taker")
    # Newer, cheaper taker fee → strictly lower total fees.
    conn.execute(
        "INSERT INTO fee_schedule (venue, tier, taker_bps, maker_bps, effective_from) "
        "VALUES ('hyperliquid', 'base', 1.0, 0.5, '2027-01-01')")
    conn.commit()
    cheap = src.simulate(positions, conn=conn, execution_style="taker",
                         as_of="2027-02-01")
    assert cheap.total_fees < base.total_fees
    conn.close()


# ---------------------------------------------------------------------------
# (b) Fill-source seam
# ---------------------------------------------------------------------------

def test_paper_fill_source_is_abstract():
    with pytest.raises(TypeError):
        paper_engine.PaperFillSource()  # type: ignore[abstract]


def test_testnet_fill_source_is_config_gated():
    # Phase 3 (P3-TFS, #11): the stub is now real — construction without
    # operator testnet credentials raises clearly, so the loop stays on
    # SimFillSource. Full coverage: tests/test_testnet_fill_source.py.
    with pytest.raises(paper_engine.TestnetCredentialsMissing,
                       match="SimFillSource"):
        paper_engine.TestnetFillSource(
            strategy_id="s", capital_usd=100.0,
            price_lookup=lambda m: 1.0, env={})


def test_sim_fill_source_is_a_paper_fill_source():
    _, closes, funding = shared_fixture()
    src = paper_engine.SimFillSource(closes=closes, funding=funding)
    assert isinstance(src, paper_engine.PaperFillSource)


# ---------------------------------------------------------------------------
# (c) Persistence
# ---------------------------------------------------------------------------

def test_run_paper_tick_persists_fills_positions_equity(seeded_ledger):
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    _strategy_row(conn, "strat_paper")
    positions, closes, funding = shared_fixture()
    src = paper_engine.SimFillSource(closes=closes, funding=funding)

    result = paper_engine.run_paper_tick(
        conn, strategy_id="strat_paper", positions=positions, fill_source=src,
        execution_style="taker", initial_capital_usd=10000.0)

    n_fills = conn.execute(
        "SELECT count(*) FROM paper_fills WHERE strategy_id='strat_paper'"
    ).fetchone()[0]
    n_eq = conn.execute(
        "SELECT count(*) FROM paper_equity WHERE strategy_id='strat_paper'"
    ).fetchone()[0]
    n_pos = conn.execute(
        "SELECT count(*) FROM paper_positions WHERE strategy_id='strat_paper'"
    ).fetchone()[0]
    assert n_fills > 0
    assert n_eq == len(result.equity_curve)
    assert n_pos >= 1  # one row per coin with a nonzero final position
    # Final equity row reconciles with the backtest equity curve * capital.
    last_eq = conn.execute(
        "SELECT equity FROM paper_equity WHERE strategy_id='strat_paper' "
        "ORDER BY t DESC LIMIT 1").fetchone()[0]
    assert last_eq == pytest.approx(
        10000.0 * float(result.equity_curve.iloc[-1]), abs=1e-6)
    conn.close()


def test_paper_fills_only_on_gauntlet_cost_bars_no_prelisting_fill(seeded_ledger):
    """Fill audit trail must agree with the cost-bearing bars in the PnL.

    The gauntlet zeroes held weight where a coin's close has never been
    observed (pre-listing leading NaNs), so the trade/cost is charged at the
    FIRST listed bar. run_paper_tick must book the fill at that SAME bar — never
    at a pre-listing NaN bar where no real price exists and the gauntlet charged
    zero cost. Otherwise the persisted fill ledger disagrees with the reconciled
    PnL it is supposed to explain (a leakage-flavored timing inconsistency).
    """
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    _strategy_row(conn, "strat_listing")

    coins = ["BTC"]
    idx = hours(8)
    # BTC unobserved (NaN close) until bar idx[4]; signal=1.0 from bar idx[0].
    closes = pd.DataFrame(
        np.array([np.nan, np.nan, np.nan, np.nan, 100.0, 101.0, 102.0, 103.0]
                 ).reshape(-1, 1),
        index=idx, columns=coins,
    )
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])

    fee_bps = costs.resolve_fee_bps(conn, execution_style="taker")
    bt = engine.run_backtest(positions, closes, funding=None, fee_bps=fee_bps)

    # The gauntlet's cost-bearing bars: bars where |Δheld| (observed-masked) > 0.
    grid = list(bt.net_returns.index)
    targets = (positions.reindex(index=closes.index, columns=coins)
               .ffill().fillna(0.0).astype(float))
    g_held = targets.shift(1).fillna(0.0).where(closes.ffill().notna(), 0.0)
    g_held = g_held.loc[grid]
    g_deltas = g_held.diff()
    g_deltas.iloc[0] = g_held.iloc[0]
    cost_bars = {paper_engine._ms_to_iso(t)
                 for t in grid if float(g_deltas.loc[t, "BTC"]) != 0.0}

    src = paper_engine.SimFillSource(closes=closes, funding=None)
    paper_engine.run_paper_tick(
        conn, strategy_id="strat_listing", positions=positions, fill_source=src,
        execution_style="taker", initial_capital_usd=10000.0)

    fill_bars = {
        r["filled_at"] for r in conn.execute(
            "SELECT filled_at FROM paper_fills WHERE strategy_id='strat_listing'"
        ).fetchall()
    }

    # No fill may be stamped at a bar whose close is NaN (pre-listing).
    nan_bars = {paper_engine._ms_to_iso(t)
                for t in grid if pd.isna(closes.loc[t, "BTC"])}
    assert not (fill_bars & nan_bars), (
        f"fills booked at pre-listing NaN-close bars: {fill_bars & nan_bars}")

    # Fill bars must equal the gauntlet's cost-bearing bars exactly.
    assert fill_bars == cost_bars, (
        f"fill bars {fill_bars} != gauntlet cost bars {cost_bars}")
    conn.close()


# ---------------------------------------------------------------------------
# (d) Ramp gate
# ---------------------------------------------------------------------------

def test_ramp_gate_eligible_only_when_all_three_met():
    # All three met → eligible.
    assert paper_engine.ramp_signoff_eligible(
        days=30, n_trades=30, paper_sharpe=0.81).eligible
    # Sharpe at exactly 0.8 is NOT > 0.8 → not eligible.
    assert not paper_engine.ramp_signoff_eligible(
        days=40, n_trades=50, paper_sharpe=0.80).eligible
    # 29 days → not eligible even with great Sharpe + trades.
    assert not paper_engine.ramp_signoff_eligible(
        days=29, n_trades=100, paper_sharpe=2.0).eligible
    # 29 trades → not eligible.
    assert not paper_engine.ramp_signoff_eligible(
        days=60, n_trades=29, paper_sharpe=2.0).eligible


def test_ramp_gate_reports_which_conditions_failed():
    g = paper_engine.ramp_signoff_eligible(days=10, n_trades=5, paper_sharpe=0.5)
    assert not g.eligible
    assert g.days_ok is False
    assert g.trades_ok is False
    assert g.sharpe_ok is False


# ---------------------------------------------------------------------------
# (e) Paper-to-live consistency check
# ---------------------------------------------------------------------------

def test_consistency_check_thresholds_pass_in_sim():
    chk = paper_engine.consistency_check(
        slippage_ratio=1.0, fill_rate=1.0, funding_drag_pct=0.0, latency_s=0.0)
    assert chk.passed
    assert chk.slippage_ok and chk.fill_rate_ok
    assert chk.funding_ok and chk.latency_ok


def test_consistency_check_flags_breaches():
    # Slippage 3x model → fail (§4: 3x = too optimistic).
    assert not paper_engine.consistency_check(
        slippage_ratio=3.0, fill_rate=1.0, funding_drag_pct=0.0,
        latency_s=0.0).passed
    # Fill rate 90% (<95%) → fail.
    assert not paper_engine.consistency_check(
        slippage_ratio=1.0, fill_rate=0.90, funding_drag_pct=0.0,
        latency_s=0.0).passed
    # Funding drag 2% (>1%) → fail.
    assert not paper_engine.consistency_check(
        slippage_ratio=1.0, fill_rate=1.0, funding_drag_pct=2.0,
        latency_s=0.0).passed
    # Latency 6s (>5s) → fail.
    assert not paper_engine.consistency_check(
        slippage_ratio=1.0, fill_rate=1.0, funding_drag_pct=0.0,
        latency_s=6.0).passed


# ---------------------------------------------------------------------------
# (f) Feeds Risk Engine L2 monitors (reuse risk/monitors.py)
# ---------------------------------------------------------------------------

def test_feeds_l2_monitors(seeded_ledger):
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    _strategy_row(conn, "strat_mon")
    # ~40 days of hourly bars so rolling_sharpe 30d window is computable.
    n = 40 * 24
    positions, closes, funding = shared_fixture(seed=3, n=n)
    src = paper_engine.SimFillSource(closes=closes, funding=funding)
    paper_engine.run_paper_tick(
        conn, strategy_id="strat_mon", positions=positions, fill_source=src,
        execution_style="taker", initial_capital_usd=10000.0)

    mon = paper_engine.feed_l2_monitors(
        conn, strategy_id="strat_mon", start_ts=closes.index[0])
    # rolling_sharpe came from risk.monitors (30/60/90 keys present).
    assert set(mon.rolling_sharpe.keys()) == {30, 60, 90}
    assert mon.rolling_sharpe[30] is not None  # >=30d of data
    # DrawdownTracker persisted a row via risk.monitors.DrawdownTracker.
    dd = conn.execute(
        "SELECT hwm, max_dd FROM drawdown_tracker WHERE strategy_id='strat_mon'"
    ).fetchone()
    assert dd is not None
    assert dd["hwm"] > 0
    conn.close()


def test_l2_funding_monitor_sees_true_funding_not_equity_delta(seeded_ledger):
    """feed_l2_monitors must feed the funding monitor the REAL signed funding
    cash flows, not total equity deltas (price PnL + funding - costs).

    Scenario: a long position with a steady POSITIVE price drift and a steady
    POSITIVE funding rate (long pays funding on HL). The true funding is a
    catastrophic bleed (-47.9% of NAV) but equity RISES because price PnL
    dominates. If the monitor is fed equity deltas it reports a +funding_pct
    and never breaches; if fed the real funding it reports -47.9% and breaches
    the seeded funding_bleed_monthly limit (2.0 → pause at < -2% NAV).
    """
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    _strategy_row(conn, "strat_fund")
    n = 40 * 24
    idx = hours(n)
    closes = pd.DataFrame(
        100.0 * np.exp(np.cumsum(np.full((n, 1), 0.001), axis=0)),
        index=idx, columns=["BTC"])
    # 5 bps/hr funding on a long → -held*rate = persistent bleed.
    funding = pd.DataFrame(np.full((n, 1), 5e-4), index=idx, columns=["BTC"])
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])

    src = paper_engine.SimFillSource(closes=closes, funding=funding)
    sim = paper_engine.run_paper_tick(
        conn, strategy_id="strat_fund", positions=positions, fill_source=src,
        execution_style="taker", initial_capital_usd=10000.0)

    # True funding is a large NEGATIVE bleed; equity nonetheless rose.
    assert sim.total_funding < -0.4  # ~ -47.9% of NAV
    assert float(sim.equity_curve.iloc[-1]) > 1.0  # equity actually went UP

    mon = paper_engine.feed_l2_monitors(
        conn, strategy_id="strat_fund", start_ts=idx[0])

    nav = 10000.0 * float(sim.equity_curve.iloc[-1])
    # feed_l2_monitors windows funding to the CURRENT calendar month only.
    # Compute the expected current-month funding pct to match.
    last_ts = datetime.fromtimestamp(int(idx[-1]) / 1000.0, tz=timezone.utc)
    current_month_flows = [
        float(r["funding"] or 0.0)
        for r in conn.execute(
            "SELECT t, funding FROM paper_equity WHERE strategy_id='strat_fund' "
            "ORDER BY t ASC"
        ).fetchall()
        if (dt := datetime.fromisoformat(r["t"])).year == last_ts.year
        and dt.month == last_ts.month
    ]
    expected_pct = sum(current_month_flows) / nav * 100.0
    # Sign AND magnitude must match the real funding (current month), not equity deltas.
    assert mon.funding_pct == pytest.approx(expected_pct, abs=1e-6)
    assert mon.funding_pct < 0  # a bleed reads negative, never positive
    # Even one month at 5bps/hr is catastrophic; must still breach.
    assert mon.funding_breached is True
    conn.close()


# ---------------------------------------------------------------------------
# (h) Funding-bleed monitor must use CURRENT-MONTH window, not full run history
# ---------------------------------------------------------------------------

def test_feed_l2_monitors_funding_uses_current_month_not_full_run(seeded_ledger):
    """A multi-month paper run with acceptable per-month bleed must NOT breach.

    Scenario: 90-day paper run, constant funding bleed of -1.5%/month NAV
    (well within the seeded funding_bleed_monthly limit of 2.0 => -2%/month).
    Before the fix, feed_l2_monitors fed ALL persisted funding rows to
    funding_exposure (no month filter), so the cumulative 3-month bleed
    (~-4.5%) falsely breached the MONTHLY threshold.  After the fix, only
    the current-calendar-month funding rows are fed; monthly bleed ~-1.5%,
    funding_breached must be False.
    """
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    _strategy_row(conn, "strat_monthly")

    # 90 days = 2160 hourly bars, starting 2026-01-01.
    n = 90 * 24
    start_ms = int(pd.Timestamp("2026-01-01", tz="UTC").timestamp() * 1000)
    idx = pd.Index(
        [start_ms + i * 3_600_000 for i in range(n)], name="t_open"
    )
    closes = pd.DataFrame(
        {"BTC": np.full(n, 100.0)},  # flat price — no price PnL noise
        index=idx,
    )
    # Per-bar funding rate: positive rate on HL means longs PAY
    # (funding_pnl = -(held * rate)), so a positive rate → bleed for longs.
    # We want -1.5%/month bleed; the gauntlet model books:
    #   funding_pnl[h] = -(held=1.0) * rate  =>  pnl = -rate per bar.
    # So rate = 0.015 / (30 * 24) gives monthly bleed = -1.5% of NAV.
    per_bar = 0.015 / (30 * 24)
    funding = pd.DataFrame({"BTC": np.full(n, per_bar)}, index=idx)
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])

    src = paper_engine.SimFillSource(closes=closes, funding=funding)
    sim = paper_engine.run_paper_tick(
        conn,
        strategy_id="strat_monthly",
        positions=positions,
        fill_source=src,
        execution_style="taker",
        initial_capital_usd=10_000.0,
    )

    # Sanity: total run bleed is ~-4.5% (3 months × -1.5%); confirms old bug
    # would sum this full amount and breach the -2%/month limit.
    assert sim.total_funding < -0.04, (
        f"total 90d funding should be < -4% (negative bleed); got {sim.total_funding:.4f}"
    )

    mon = paper_engine.feed_l2_monitors(
        conn, strategy_id="strat_monthly", start_ts=idx[0]
    )

    # After the fix: funding_pct reflects the CURRENT MONTH only (~-1.5%),
    # so it must NOT breach the -2%/month limit.
    assert mon.funding_breached is False, (
        f"funding_pct={mon.funding_pct:.4f}% breached monthly limit — "
        "feed_l2_monitors is passing full run history to funding_exposure "
        "instead of the current-month window"
    )
    # funding_pct should be roughly one month's bleed (within ±0.5% tolerance).
    assert -2.0 <= mon.funding_pct <= 0.0, (
        f"monthly funding_pct {mon.funding_pct:.4f}% outside expected [-2%, 0%]"
    )
    conn.close()


# ---------------------------------------------------------------------------
# (g) Real-feed smoke (market_data.db opened READ-ONLY; skipped if absent)
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not REAL_MARKET_DB.exists(), reason="no market_data.db")
def test_real_feed_loader_is_read_only(seeded_ledger):
    conn = sqlite3.connect(seeded_ledger)
    conn.row_factory = sqlite3.Row
    feed = sqlite3.connect(f"file:{REAL_MARKET_DB}?mode=ro", uri=True)
    closes = engine.load_closes(feed, ["BTC"], interval="1h")
    feed.close()
    if closes.empty or len(closes) < 50:
        pytest.skip("insufficient BTC candles")
    closes = closes.iloc[:200]
    positions = pd.DataFrame({"BTC": [0.3]}, index=[closes.index[0]])
    src = paper_engine.SimFillSource(closes=closes, funding=None)
    sim = src.simulate(positions, conn=conn, execution_style="taker")
    assert np.isfinite(sim.equity_curve.to_numpy()).all()
    conn.close()
