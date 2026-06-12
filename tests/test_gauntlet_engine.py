"""E1 — gauntlet backtest engine + cost model (KUBERA_V2_DESIGN.md §4).

Tests-first (CLAUDE.md bug loop). Feature groups:

(a) ORACLE: an independent NAIVE loop-based reference implementation (plain
    Python loops over hours/coins, written from the spec, not from engine
    internals).  The vectorized engine must match it to 1e-9 on gross and net
    for synthetic fixtures: multi-coin, sign flips, funding, per-coin spreads,
    cost_multiplier.  The naive oracle never skips.

(b) Timing convention: positions are effective at the NEXT bar after the
    signal — no lookahead.  Position held over hour h earns
    weight * (close[h+1]/close[h] - 1).

(c) Cost model: fee_bps from the fee_schedule table by execution_style
    (taker/maker/mixed=avg, versioned by effective_from) + half_spread_bps +
    impact_bps, charged on |Δweight| notional; cost_multiplier hook for the
    3x cost-sensitivity gauntlet test.  No hardcoded fee constants — fee
    values asserted here come from orchestrator.seeds via a temp ledger.

(d) Funding: hourly signed cash flow on held notional; long pays positive
    funding on HL.

(e) vectorbt cross-check (skip-with-reason allowed for vectorbt ONLY).

(f) Smoke: real firm/market_data.db opened READ-ONLY (skipped if absent),
    trivial BTC momentum end-to-end, finite results + nonzero costs.

All writes go to temp DBs (tmp_path).  firm/ledger.db and firm/market_data.db
are never written.
"""
from __future__ import annotations

import importlib
import math
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from gauntlet import costs, engine

REAL_MARKET_DB = Path(__file__).parent.parent / "firm" / "market_data.db"


# ---------------------------------------------------------------------------
# Naive loop-based reference implementation (the oracle)
# ---------------------------------------------------------------------------
# Written directly from the spec with plain Python loops; deliberately NOT a
# rearrangement of the engine's vectorized code.

def naive_backtest(
    positions: pd.DataFrame,
    closes: pd.DataFrame,
    funding: pd.DataFrame | None,
    fee_bps: float,
    half_spread_bps,
    impact_bps,
    cost_multiplier: float,
):
    """Reference loop implementation. Returns (gross list, net list).

    Convention under test: target signaled at bar t is held over the hour
    starting at bar t+1; the position held over hour h earns
    w * (close[h+1]/close[h] - 1).  Funding: HL settles the hold over hour
    [h, h+1) AT the boundary h+1 with the rate stamped h+1, so the rate at
    idx[i+1] applies to the position held over hour idx[i] (long pays
    positive funding).  Costs are charged on |Δweight| at the bar where the
    new position takes effect.
    Gross = price PnL + funding (pre-cost); net = gross - trading costs.
    NaN closes: interior NaN = price persistence (use last observed close);
    a coin with no observed close yet is unlisted — its weight is forced to
    0 and it accrues no costs and no funding.
    """
    idx = list(closes.index)
    coins = list(closes.columns)

    # Last-observed close per coin at each bar (None = never observed yet).
    last_close = {c: None for c in coins}
    ffclose_at = []
    for i in range(len(idx)):
        for c in coins:
            v = float(closes[c].iloc[i])
            if not math.isnan(v):
                last_close[c] = v
        ffclose_at.append(dict(last_close))

    def coin_bps(c):
        hs = half_spread_bps[c] if isinstance(half_spread_bps, dict) else half_spread_bps
        im = impact_bps[c] if isinstance(impact_bps, dict) else impact_bps
        return fee_bps + hs + im

    # Forward-fill targets onto the close grid (0 before the first signal).
    target = {c: 0.0 for c in coins}
    targets_at = []
    for t in idx:
        if t in positions.index:
            for c in coins:
                if c in positions.columns:
                    v = positions.loc[t, c]
                    if not (isinstance(v, float) and math.isnan(v)):
                        target[c] = float(v)
        targets_at.append(dict(target))

    gross_out, net_out = [], []
    prev_held = {c: 0.0 for c in coins}
    for i in range(len(idx) - 1):  # last bar has no next close
        raw = targets_at[i - 1] if i >= 1 else {c: 0.0 for c in coins}
        # Coin not listed yet at bar i -> weight forced to 0.
        held = {c: (raw[c] if ffclose_at[i][c] is not None else 0.0)
                for c in coins}
        price_pnl = 0.0
        fund_pnl = 0.0
        cost = 0.0
        for c in coins:
            if ffclose_at[i][c] is not None:
                r = ffclose_at[i + 1][c] / ffclose_at[i][c] - 1.0
            else:
                r = 0.0
            price_pnl += held[c] * r
            cost += abs(held[c] - prev_held[c]) * coin_bps(c) / 1e4 * cost_multiplier
            # settlement boundary for the hold over [idx[i], idx[i+1]) is idx[i+1]
            if funding is not None and idx[i + 1] in funding.index and c in funding.columns:
                f = funding.loc[idx[i + 1], c]
                if not (isinstance(f, float) and math.isnan(f)):
                    fund_pnl -= held[c] * float(f)
        gross_out.append(price_pnl + fund_pnl)
        net_out.append(price_pnl + fund_pnl - cost)
        prev_held = held
    return gross_out, net_out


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


def hours(n: int) -> pd.Index:
    """n hourly bar timestamps in epoch ms (matches candles.t_open)."""
    start = 1753956000000
    return pd.Index([start + i * 3_600_000 for i in range(n)], name="t_open")


def random_fixture(seed: int = 7, n: int = 200, coins=("BTC", "ETH", "SOL", "DOGE")):
    """Multi-coin fixture with sign flips, gaps between signals, funding."""
    rng = np.random.default_rng(seed)
    idx = hours(n)
    closes = pd.DataFrame(
        100.0 * np.exp(np.cumsum(rng.normal(0, 0.01, size=(n, len(coins))), axis=0)),
        index=idx, columns=list(coins),
    )
    sig_idx = idx[::5]  # signal every 5 hours
    positions = pd.DataFrame(
        rng.choice([-1.0, -0.5, 0.0, 0.5, 1.0], size=(len(sig_idx), len(coins))) * 0.4,
        index=sig_idx, columns=list(coins),
    )
    funding = pd.DataFrame(
        rng.normal(1e-5, 3e-5, size=(n, len(coins))), index=idx, columns=list(coins),
    )
    return positions, closes, funding


def assert_matches_oracle(positions, closes, funding, *, fee_bps,
                          half_spread_bps=0.0, impact_bps=0.0, cost_multiplier=1.0):
    res = engine.run_backtest(
        positions, closes, funding=funding, fee_bps=fee_bps,
        half_spread_bps=half_spread_bps, impact_bps=impact_bps,
        cost_multiplier=cost_multiplier,
    )
    ref_gross, ref_net = naive_backtest(
        positions, closes, funding, fee_bps, half_spread_bps, impact_bps,
        cost_multiplier,
    )
    assert len(res.gross_returns) == len(ref_gross)
    np.testing.assert_allclose(res.gross_returns.to_numpy(), ref_gross,
                               rtol=0, atol=1e-9)
    np.testing.assert_allclose(res.net_returns.to_numpy(), ref_net,
                               rtol=0, atol=1e-9)
    return res


# ---------------------------------------------------------------------------
# (a) Oracle agreement
# ---------------------------------------------------------------------------

def test_oracle_single_coin_no_costs():
    idx = hours(6)
    closes = pd.DataFrame({"BTC": [100.0, 110.0, 99.0, 105.0, 105.0, 120.0]}, index=idx)
    positions = pd.DataFrame({"BTC": [1.0, 1.0, 0.0, -1.0, 0.0, 0.0]}, index=idx)
    assert_matches_oracle(positions, closes, None, fee_bps=0.0)


def test_oracle_multi_coin_sign_flips_with_costs():
    idx = hours(8)
    closes = pd.DataFrame(
        {"BTC": [100, 101, 99, 103, 102, 104, 101, 100],
         "ETH": [10, 10.5, 10.2, 9.8, 10.1, 10.4, 10.0, 9.9]},
        index=idx, dtype=float,
    )
    positions = pd.DataFrame(
        {"BTC": [0.5, -0.5, -0.5, 1.0, 0.0, 0.0, 0.3, 0.3],
         "ETH": [-0.5, -0.5, 0.5, 0.5, -1.0, 0.0, 0.2, 0.2]},
        index=idx,
    )
    assert_matches_oracle(positions, closes, None, fee_bps=4.5,
                          half_spread_bps=1.0, impact_bps=0.5)


def test_oracle_with_funding():
    positions, closes, funding = random_fixture(seed=11, n=50)
    assert_matches_oracle(positions, closes, funding, fee_bps=3.0,
                          half_spread_bps=1.0)


def test_oracle_random_multi_coin_per_coin_spreads():
    positions, closes, funding = random_fixture(seed=7, n=200)
    half_spread = {"BTC": 0.5, "ETH": 0.8, "SOL": 1.5, "DOGE": 2.5}
    assert_matches_oracle(positions, closes, funding, fee_bps=4.5,
                          half_spread_bps=half_spread, impact_bps=0.25)


def test_oracle_3x_cost_multiplier():
    positions, closes, funding = random_fixture(seed=13, n=120)
    assert_matches_oracle(positions, closes, funding, fee_bps=4.5,
                          half_spread_bps=1.0, cost_multiplier=3.0)


def test_oracle_sparse_signals_forward_filled():
    """Signals on a sparse subset of bars hold (ffill) until the next signal."""
    idx = hours(10)
    closes = pd.DataFrame(
        {"BTC": np.linspace(100, 118, 10)}, index=idx)
    positions = pd.DataFrame({"BTC": [1.0, -1.0]}, index=[idx[2], idx[6]])
    res = assert_matches_oracle(positions, closes, None, fee_bps=4.5)
    # held: bars 0-2 flat, 3-6 long, 7-8 short
    assert res.gross_returns.iloc[0] == 0.0
    assert res.gross_returns.iloc[4] > 0
    assert res.gross_returns.iloc[8] < 0


# ---------------------------------------------------------------------------
# (b) Timing — no lookahead
# ---------------------------------------------------------------------------

def test_no_lookahead_signal_cannot_capture_same_bar_return():
    """A signal at bar t must NOT earn the t -> t+1 return (it earns t+1 -> t+2)."""
    idx = hours(5)
    closes = pd.DataFrame({"BTC": [100.0, 100.0, 200.0, 200.0, 200.0]}, index=idx)
    # Signal long exactly at the bar whose next-close doubles. A lookahead
    # implementation would book +100%; the correct engine books 0.
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[1]])
    res = engine.run_backtest(positions, closes, fee_bps=0.0)
    assert res.gross_returns.abs().max() == 0.0


def test_cost_charged_at_bar_position_takes_effect():
    idx = hours(4)
    closes = pd.DataFrame({"BTC": [100.0, 100.0, 100.0, 100.0]}, index=idx)
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])
    res = engine.run_backtest(positions, closes, fee_bps=10.0)
    # Held from bar 1; entry cost = |Δw|=1 * 10bps at bar 1.
    assert res.net_returns.iloc[0] == 0.0
    assert res.net_returns.iloc[1] == pytest.approx(-10.0 / 1e4, abs=1e-12)
    assert res.net_returns.iloc[2] == 0.0


# ---------------------------------------------------------------------------
# NaN close convention — PnL base and cost base never diverge
# ---------------------------------------------------------------------------

def test_unlisted_coin_leading_nans_charge_no_costs_or_funding():
    """Before a coin's first observed close (leading NaNs), held weight is
    forced to 0: no price PnL, no costs, no funding.  Costs/funding must
    never accrue on weight whose price-PnL base was silently zeroed."""
    idx = hours(6)
    closes = pd.DataFrame(
        {"BTC": [100.0] * 6,
         "NEW": [np.nan, np.nan, np.nan, 50.0, 51.0, 52.0]},
        index=idx,
    )
    positions = pd.DataFrame({"BTC": [0.0], "NEW": [1.0]}, index=[idx[0]])
    funding = pd.DataFrame({"BTC": [1e-3] * 6, "NEW": [1e-3] * 6}, index=idx)
    res = engine.run_backtest(positions, closes, funding=funding, fee_bps=10.0)
    # Bars 1-2: NEW never observed yet -> weight 0, zero cost, zero funding.
    assert res.net_returns.iloc[1] == 0.0, \
        "cost/funding accrued on a coin whose close was never observed"
    assert res.net_returns.iloc[2] == 0.0
    # Listing at bar 3: entry cost (10bps) + funding + price return all start.
    assert res.net_returns.iloc[3] == pytest.approx(
        (51.0 / 50.0 - 1.0) - 10.0 / 1e4 - 1e-3)


def test_interior_nan_close_gap_is_price_persistence():
    """A mid-series NaN close is price persistence (benign HL gap): zero
    return over the gap bar, full gap-spanning return at resumption — not a
    silently zeroed PnL hole."""
    idx = hours(5)
    closes = pd.DataFrame({"BTC": [100.0, 110.0, np.nan, 130.0, 140.0]}, index=idx)
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])
    res = engine.run_backtest(positions, closes, fee_bps=0.0)
    assert res.gross_returns.iloc[1] == 0.0  # ffilled 110 -> 110
    assert res.gross_returns.iloc[2] == pytest.approx(130.0 / 110.0 - 1.0), \
        "gap-spanning return silently zeroed by NaN close"
    assert res.gross_returns.iloc[3] == pytest.approx(140.0 / 130.0 - 1.0)


def test_oracle_agreement_with_nan_holes_every_coin():
    """Engine and (independently updated) naive oracle agree on a fixture
    with leading NaNs and interior NaN holes in every coin."""
    positions, closes, funding = random_fixture(seed=17, n=120)
    closes = closes.copy()
    closes.iloc[:30, closes.columns.get_loc("SOL")] = np.nan   # late listing
    closes.iloc[:55, closes.columns.get_loc("DOGE")] = np.nan  # later listing
    rng = np.random.default_rng(99)
    for c in closes.columns:  # interior holes in EVERY coin
        holes = rng.choice(np.arange(60, 115), size=8, replace=False)
        closes.iloc[holes, closes.columns.get_loc(c)] = np.nan
    assert_matches_oracle(positions, closes, funding, fee_bps=4.5,
                          half_spread_bps=1.0)


def test_off_grid_positions_index_raises_not_silent_flat():
    """A positions label not on the close grid must raise, never silently
    reindex-drop into a flat zero-trade backtest."""
    idx = hours(6)
    closes = pd.DataFrame({"BTC": np.linspace(100, 110, 6)}, index=idx)
    off_grid = pd.Index([int(idx[2]) + 1])  # 1ms off the grid
    positions = pd.DataFrame({"BTC": [1.0]}, index=off_grid)
    with pytest.raises(ValueError, match="positions"):
        engine.run_backtest(positions, closes, fee_bps=4.5)


# ---------------------------------------------------------------------------
# (c) Cost model — fees from fee_schedule table
# ---------------------------------------------------------------------------

def test_fee_bps_taker_maker_mixed_from_seeded_table(seeded_ledger):
    conn = sqlite3.connect(seeded_ledger)
    taker = costs.resolve_fee_bps(conn, execution_style="taker")
    maker = costs.resolve_fee_bps(conn, execution_style="maker")
    mixed = costs.resolve_fee_bps(conn, execution_style="mixed")
    # Values come from orchestrator.seeds (design §4: HL base tier), not from
    # constants in gauntlet code.
    row = conn.execute(
        "SELECT taker_bps, maker_bps FROM fee_schedule "
        "WHERE venue='hyperliquid' AND tier='base'").fetchone()
    assert taker == row[0]
    assert maker == row[1]
    assert mixed == pytest.approx((row[0] + row[1]) / 2.0)
    conn.close()


def test_fee_bps_versioned_by_effective_from(seeded_ledger):
    conn = sqlite3.connect(seeded_ledger)
    conn.execute(
        "INSERT INTO fee_schedule (venue, tier, taker_bps, maker_bps, effective_from) "
        "VALUES ('hyperliquid', 'base', 3.0, 1.0, '2027-01-01')")
    conn.commit()
    old = costs.resolve_fee_bps(conn, execution_style="taker", as_of="2026-06-15")
    new = costs.resolve_fee_bps(conn, execution_style="taker", as_of="2027-02-01")
    assert old == 4.5
    assert new == 3.0
    conn.close()


def test_fee_bps_unknown_style_raises(seeded_ledger):
    conn = sqlite3.connect(seeded_ledger)
    with pytest.raises(ValueError):
        costs.resolve_fee_bps(conn, execution_style="yolo")
    conn.close()


def test_fee_bps_missing_venue_raises(seeded_ledger):
    conn = sqlite3.connect(seeded_ledger)
    with pytest.raises(ValueError):
        costs.resolve_fee_bps(conn, execution_style="taker", venue="nope")
    conn.close()


def test_cost_multiplier_scales_drag_exactly_3x():
    positions, closes, funding = random_fixture(seed=21, n=150)
    r1 = engine.run_backtest(positions, closes, funding=funding, fee_bps=4.5,
                             half_spread_bps=1.0, cost_multiplier=1.0)
    r3 = engine.run_backtest(positions, closes, funding=funding, fee_bps=4.5,
                             half_spread_bps=1.0, cost_multiplier=3.0)
    drag1 = (r1.gross_returns - r1.net_returns).to_numpy()
    drag3 = (r3.gross_returns - r3.net_returns).to_numpy()
    np.testing.assert_allclose(drag3, 3.0 * drag1, rtol=0, atol=1e-12)
    assert r3.annualized_cost_drag == pytest.approx(3.0 * r1.annualized_cost_drag)


# ---------------------------------------------------------------------------
# (d) Funding sign — long pays positive funding on HL
# ---------------------------------------------------------------------------

def test_funding_long_pays_positive_funding():
    idx = hours(5)
    closes = pd.DataFrame({"BTC": [100.0] * 5}, index=idx)  # flat: pure funding
    funding = pd.DataFrame({"BTC": [0.001] * 5}, index=idx)
    long_pos = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])
    short_pos = pd.DataFrame({"BTC": [-1.0]}, index=[idx[0]])
    res_long = engine.run_backtest(long_pos, closes, funding=funding, fee_bps=0.0)
    res_short = engine.run_backtest(short_pos, closes, funding=funding, fee_bps=0.0)
    # Held over bars 1..3 (bar 0 flat, last bar dropped): 3 settlements.
    assert res_long.total_funding == pytest.approx(-0.003)
    assert res_short.total_funding == pytest.approx(0.003)
    assert res_long.gross_returns.sum() == pytest.approx(-0.003)


def test_funding_settles_hold_hour_at_next_boundary_rate():
    """HL settles the hold over [h, h+1) AT h+1 with the rate stamped h+1.
    The engine must charge rate[h+1] to the hold over [h, h+1), not rate[h]
    (one settlement boundary early)."""
    idx = hours(4)
    closes = pd.DataFrame({"BTC": [100.0] * 4}, index=idx)
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])  # held bars 1..2
    funding = pd.DataFrame({"BTC": [0.0, 0.0, 1e-3, 0.0]}, index=idx)
    res = engine.run_backtest(positions, closes, funding=funding, fee_bps=0.0)
    # The only nonzero rate is stamped idx[2]: it settles the hold over
    # [idx[1], idx[2]) and is booked at bar 1 — NOT the hold over
    # [idx[2], idx[3]).
    assert res.gross_returns.iloc[1] == pytest.approx(-1e-3), \
        "rate stamped h+1 must settle the hold over [h, h+1)"
    assert res.gross_returns.iloc[2] == 0.0
    assert res.total_funding == pytest.approx(-1e-3)


# ---------------------------------------------------------------------------
# Outputs dataclass
# ---------------------------------------------------------------------------

def test_outputs_stats_consistency():
    positions, closes, funding = random_fixture(seed=5, n=300)
    res = engine.run_backtest(positions, closes, funding=funding, fee_bps=4.5,
                              half_spread_bps=1.0)
    n = len(closes) - 1  # last bar has no next close
    assert len(res.net_returns) == n
    assert len(res.gross_returns) == n
    assert len(res.equity_curve) == n
    # equity curve compounds net returns
    np.testing.assert_allclose(
        res.equity_curve.to_numpy(),
        (1.0 + res.net_returns).cumprod().to_numpy(), rtol=0, atol=1e-12)
    # cost drag annualized from hourly bars (8760/yr), gross minus net
    expected_drag = float((res.gross_returns - res.net_returns).mean()) * 8760.0
    assert res.annualized_cost_drag == pytest.approx(expected_drag)
    assert res.annualized_cost_drag > 0
    # total_fees is the sum of per-bar cost deductions
    assert res.total_fees == pytest.approx(
        float((res.gross_returns - res.net_returns).sum()))
    # sharpe annualized from hourly with sqrt(8760)
    nr = res.net_returns.to_numpy()
    expected_sharpe = float(nr.mean() / nr.std(ddof=1)) * math.sqrt(8760.0)
    assert res.sharpe == pytest.approx(expected_sharpe)
    # max drawdown in (0, 1]
    eq = res.equity_curve
    expected_mdd = float((1.0 - eq / eq.cummax()).max())
    assert res.max_drawdown == pytest.approx(expected_mdd)
    assert res.turnover > 0
    assert res.n_trades > 0
    assert all(map(math.isfinite, [res.sharpe, res.max_drawdown, res.turnover,
                                   res.total_fees, res.total_funding,
                                   res.annualized_cost_drag]))


def test_trade_and_turnover_counting():
    idx = hours(6)
    closes = pd.DataFrame({"BTC": [100.0] * 6, "ETH": [10.0] * 6}, index=idx)
    positions = pd.DataFrame(
        {"BTC": [1.0, 1.0, -1.0, -1.0, -1.0, -1.0],
         "ETH": [0.0, 0.5, 0.5, 0.5, 0.5, 0.5]},
        index=idx,
    )
    res = engine.run_backtest(positions, closes, fee_bps=1.0)
    # Effective held (shift 1): BTC enters +1 (bar1), flips to -1 (bar3);
    # ETH enters +0.5 (bar2).  3 fills, turnover = 1 + 2 + 0.5.
    assert res.n_trades == 3
    assert res.turnover == pytest.approx(3.5)


def test_flat_positions_zero_everything():
    idx = hours(10)
    closes = pd.DataFrame({"BTC": np.linspace(100, 150, 10)}, index=idx)
    positions = pd.DataFrame({"BTC": [0.0]}, index=[idx[0]])
    res = engine.run_backtest(positions, closes, fee_bps=4.5)
    assert res.gross_returns.abs().sum() == 0.0
    assert res.n_trades == 0
    assert res.turnover == 0.0
    assert res.total_fees == 0.0
    assert res.sharpe == 0.0


# ---------------------------------------------------------------------------
# DB loaders (temp market_data.db via datax.store)
# ---------------------------------------------------------------------------

@pytest.fixture
def temp_market_db(tmp_path):
    store = importlib.import_module("datax.store")
    conn = store.connect(tmp_path / "market_data.db")
    store.init_schema(conn)
    idx = hours(5)
    candles = []
    for c, base in (("BTC", 100.0), ("ETH", 10.0)):
        for i, t in enumerate(idx):
            px = base * (1 + 0.01 * i)
            candles.append({"coin": c, "interval": "1h", "t_open": int(t),
                            "open": px, "high": px, "low": px, "close": px,
                            "volume": 1.0, "trade_count": 1})
    store.upsert_candles(conn, candles)
    store.upsert_funding(conn, [
        {"coin": "BTC", "time": int(t), "funding_rate": 1e-5, "premium": 0.0}
        for t in idx
    ])
    return conn


def test_load_closes_wide_frame(temp_market_db):
    closes = engine.load_closes(temp_market_db, ["BTC", "ETH"])
    assert list(closes.columns) == ["BTC", "ETH"]
    assert len(closes) == 5
    assert closes["BTC"].iloc[0] == pytest.approx(100.0)
    assert closes["ETH"].iloc[-1] == pytest.approx(10.0 * 1.04)
    assert closes.index.is_monotonic_increasing


def test_load_funding_floors_settlement_jitter_to_hour_grid(tmp_path):
    """funding.time carries settlement jitter 0..~15min past the hour (real
    DB: 124/8760 BTC rows exactly on grid).  load_funding must floor times
    to the hour grid so they align with candles.t_open; duplicates flooring
    into the same hour keep the LAST (latest raw time) settlement."""
    store = importlib.import_module("datax.store")
    conn = store.connect(tmp_path / "market_data.db")
    store.init_schema(conn)
    idx = hours(4)
    jitter = [52, 887_645, 3, 0]  # observed real-DB jitter range incl. 0
    store.upsert_funding(conn, [
        {"coin": "BTC", "time": int(t) + j, "funding_rate": 1e-5 * (i + 1),
         "premium": 0.0}
        for i, (t, j) in enumerate(zip(idx, jitter))
    ])
    # Second settlement flooring into hour idx[1], later raw time -> wins.
    store.upsert_funding(conn, [
        {"coin": "BTC", "time": int(idx[1]) + 900_000, "funding_rate": 9e-5,
         "premium": 0.0}
    ])
    funding = engine.load_funding(conn, ["BTC"])
    assert list(funding.index) == [int(t) for t in idx], \
        "load_funding must return hour-grid timestamps, not raw jittered ones"
    np.testing.assert_allclose(
        funding["BTC"].to_numpy(), [1e-5, 9e-5, 3e-5, 4e-5], rtol=0, atol=1e-12)


def test_run_backtest_rejects_misaligned_funding_index():
    """Silent-misalignment guard: a funding frame whose index labels miss the
    close grid must raise, never silently zero funding PnL (real-DB effect:
    31x understatement of total_funding)."""
    idx = hours(8)
    closes = pd.DataFrame({"BTC": [100.0] * 8}, index=idx)
    positions = pd.DataFrame({"BTC": [1.0]}, index=[idx[0]])
    jittered = pd.Index([int(t) + 52 for t in idx])
    funding = pd.DataFrame({"BTC": [1e-3] * 8}, index=jittered)
    with pytest.raises(ValueError, match="funding"):
        engine.run_backtest(positions, closes, funding=funding, fee_bps=0.0)


def test_load_funding_wide_frame(temp_market_db):
    funding = engine.load_funding(temp_market_db, ["BTC"])
    assert list(funding.columns) == ["BTC"]
    assert len(funding) == 5
    np.testing.assert_allclose(funding["BTC"].to_numpy(), 1e-5, rtol=0, atol=1e-12)


# ---------------------------------------------------------------------------
# (e) vectorbt cross-check — skip-with-reason allowed for vectorbt ONLY
# ---------------------------------------------------------------------------

def test_vectorbt_cross_check_single_asset_full_weight():
    """Cross-check timing + compounding against vectorbt on a no-cost case.

    Engine model is weight-of-NAV (implicit per-bar rebalance to target), so
    exact agreement with a unit-based simulator holds for a single asset at
    100% weight with zero fees — that pins the timing convention and equity
    compounding.  Fee accounting is pinned by the naive oracle instead.
    """
    try:
        import vectorbt as vbt
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"vectorbt unavailable: {exc}")

    rng = np.random.default_rng(3)
    n = 60
    dt_idx = pd.date_range("2026-01-01", periods=n, freq="h")
    close = pd.Series(100.0 * np.exp(np.cumsum(rng.normal(0, 0.01, n))),
                      index=dt_idx)
    closes = close.to_frame("BTC")
    positions = pd.DataFrame({"BTC": [1.0]}, index=[dt_idx[0]])
    res = engine.run_backtest(positions, closes, fee_bps=0.0)

    try:
        size = pd.Series(np.nan, index=dt_idx)
        size.iloc[1] = 1.0  # engine holds from bar 1 (next bar after signal)
        pf = vbt.Portfolio.from_orders(
            close, size=size, size_type="targetpercent",
            init_cash=1.0, fees=0.0, freq="1h",
        )
        vbt_rets = pf.returns()
    except Exception as exc:
        pytest.skip(f"vectorbt API incompatible with targetpercent orders: {exc}")

    # Engine net_returns[h] is the return over hour [h, h+1); vectorbt books
    # the same return at bar h+1.  Bars 1..n-2 of ours == bars 2..n-1 of vbt.
    np.testing.assert_allclose(
        res.net_returns.to_numpy()[1:], vbt_rets.to_numpy()[2:],
        rtol=0, atol=1e-9)


# ---------------------------------------------------------------------------
# (f) Real-DB smoke test — READ-ONLY, skipped if absent
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not REAL_MARKET_DB.exists(),
                    reason="firm/market_data.db not present")
def test_real_db_btc_momentum_smoke(seeded_ledger):
    conn = sqlite3.connect(f"file:{REAL_MARKET_DB}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        closes = engine.load_closes(conn, ["BTC"])
        funding = engine.load_funding(conn, ["BTC"])
    finally:
        conn.close()
    if closes.empty:
        pytest.skip("no BTC 1h candles in firm/market_data.db")
    closes = closes.iloc[-2000:]

    # Trivial 24h momentum: sign of trailing 24-bar return.
    mom = closes["BTC"].pct_change(24)
    positions = np.sign(mom).fillna(0.0).to_frame("BTC")

    fee_conn = sqlite3.connect(seeded_ledger)
    fee_bps = costs.resolve_fee_bps(fee_conn, execution_style="taker")
    fee_conn.close()

    res = engine.run_backtest(positions, closes, funding=funding,
                              fee_bps=fee_bps, half_spread_bps=1.0)
    assert np.isfinite(res.net_returns.to_numpy()).all()
    assert np.isfinite(res.equity_curve.to_numpy()).all()
    assert (res.equity_curve > 0).all()
    for v in (res.sharpe, res.max_drawdown, res.turnover, res.total_fees,
              res.total_funding, res.annualized_cost_drag):
        assert math.isfinite(v)
    assert res.n_trades > 0
    assert res.total_fees > 0
    assert res.annualized_cost_drag > 0
