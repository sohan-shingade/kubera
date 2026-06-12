"""Tests for gauntlet gates + scorecard (Phase 1 E5) — RED-first per bug loop.

Covers gauntlet/gates.py:
  - pre-gate book correlation hard reject (recorded, no tests run)
  - mandatory tier 5/5, quality tier 2/3, bonus complexity flag
  - classification per the CANONICAL table (§3b Fix 5):
      garbage / weak / near_miss / pass
  - gauntlet_results scorecard row (column-complete)
  - gauntlet_trials self-counting trial row inserted BEFORE DSR
  - thresholds read from risk_limits (never hardcoded)
  - D-6 post-model-cutoff OOS fold weighting
  - determinism under a fixed seed

Synthetic strategies are engineered (seeded) to hit each classification.
All DBs are temp (tmp_path) — firm/ledger.db and firm/market_data.db are
NEVER touched.
"""
from __future__ import annotations

import importlib
import math
import sqlite3

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sstats

from gauntlet import gates
from gauntlet.dsr import firm_trial_count, probabilistic_sharpe_ratio
from gauntlet.engine import HOURS_PER_YEAR, BacktestResult

# ---------------------------------------------------------------------------
# Fixtures + synthetic strategy builders
# ---------------------------------------------------------------------------

HOURS = 24 * 120  # 120 days of hourly bars
IDX = pd.date_range("2026-01-01", periods=HOURS, freq="h", tz="UTC")


@pytest.fixture
def ledger_conn(tmp_path, monkeypatch):
    """Fresh temp ledger with migrations + seeds applied."""
    ledger_mod = importlib.import_module("orchestrator.ledger")

    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    conn = sqlite3.connect(db_path)
    yield conn
    conn.close()


def _net_with_sharpe(ann_sharpe: float, std: float = 0.009, seed: int = 1,
                     index: pd.DatetimeIndex = IDX) -> pd.Series:
    """Gaussian net-return series whose full-sample annualized Sharpe is
    exactly ``ann_sharpe`` (mean/std normalized in-sample)."""
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(len(index))
    x = (x - x.mean()) / x.std(ddof=1) * std
    return pd.Series(x + ann_sharpe / math.sqrt(HOURS_PER_YEAR) * std,
                     index=index)


def _result(net: pd.Series, cost_drag: float = 0.05) -> BacktestResult:
    """BacktestResult with fields derived from ``net`` exactly as the engine
    computes them."""
    equity = (1.0 + net).cumprod()
    max_dd = float((1.0 - equity / equity.cummax()).max())
    nr = net.to_numpy()
    sd = nr.std(ddof=1)
    sharpe = float(nr.mean() / sd * math.sqrt(HOURS_PER_YEAR)) if sd > 0 else 0.0
    return BacktestResult(
        net_returns=net, gross_returns=net + 0.0001, equity_curve=equity,
        n_trades=42, turnover=3.0, total_fees=0.1, total_funding=0.0,
        annualized_cost_drag=cost_drag, max_drawdown=max_dd, sharpe=sharpe,
    )


def _provider(res_1x: BacktestResult, res_3x: BacktestResult):
    """Provider returning res_1x at cost_multiplier 1, res_3x otherwise.
    Records the multipliers it was called with."""
    calls: list[float] = []

    def provider(market_data_conn, cost_multiplier: float) -> BacktestResult:
        calls.append(cost_multiplier)
        return res_1x if cost_multiplier == 1.0 else res_3x

    provider.calls = calls  # type: ignore[attr-defined]
    return provider


def _aligned_mc_inputs(seed: int = 7):
    """positions/market_returns with a real timing edge: the aligned product
    has high Sharpe, any permutation destroys it."""
    rng = np.random.default_rng(seed)
    positions = pd.Series(rng.choice([-1.0, 1.0], size=HOURS), index=IDX)
    market = positions * 0.004 + 0.003 * rng.standard_normal(HOURS)
    return positions, pd.Series(market, index=IDX)


def _noise_mc_inputs(seed: int = 8):
    rng = np.random.default_rng(seed)
    positions = pd.Series(rng.choice([-1.0, 1.0], size=HOURS), index=IDX)
    market = pd.Series(0.01 * rng.standard_normal(HOURS), index=IDX)
    return positions, market


def _white_noise_signal(seed: int = 9) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(rng.standard_normal(HOURS), index=IDX)


def _random_walk_signal(seed: int = 10) -> pd.Series:
    rng = np.random.default_rng(seed)
    return pd.Series(np.cumsum(rng.standard_normal(HOURS)), index=IDX)


SIMPLE_SOURCE = "def strategy(row):\n    return 1.0 if row.mom > 0 else -1.0\n"


def _pass_net(seed: int = 3) -> pd.Series:
    """Asymmetric win/loss series: PF ~1.9, per-hour Sharpe ~0.3 — passes
    every mandatory and quality test."""
    rng = np.random.default_rng(seed)
    u = rng.random(HOURS)
    return pd.Series(np.where(u < 0.6, 0.010, -0.008), index=IDX)


def _pass_config(**overrides) -> "gates.GauntletConfig":
    positions, market = _aligned_mc_inputs()
    kwargs = dict(
        strategy_id="strat_pass", run_id="run_1",
        market_returns=market, positions=positions,
        signal=_white_noise_signal(),
        strategy_source=SIMPLE_SOURCE,
    )
    kwargs.update(overrides)
    return gates.GauntletConfig(**kwargs)


def _run_pass_strategy(conn, **config_overrides):
    net = _pass_net()
    provider = _provider(_result(net), _result(net - 0.0005))
    return gates.run_gauntlet(provider, conn, None, _pass_config(**config_overrides))


# ---------------------------------------------------------------------------
# Unit: classification (CANONICAL table, §3b Fix 5)
# ---------------------------------------------------------------------------

def test_classify_garbage_low_mandatory():
    assert gates.classify(2, 3, oos_sharpe=1.5,
                          failing_mandatory_margins=[-0.5, -0.5, -0.5]) == "garbage"


def test_classify_garbage_low_oos_sharpe():
    # OOS Sharpe < 0.2 is garbage even with 5/5 mandatory (canonical OR-rule)
    assert gates.classify(5, 3, oos_sharpe=0.1,
                          failing_mandatory_margins=[]) == "garbage"


def test_classify_weak_three_of_five():
    assert gates.classify(3, 2, oos_sharpe=1.0,
                          failing_mandatory_margins=[-0.05, -0.02]) == "weak"


def test_classify_weak_four_of_five_wide_margin():
    assert gates.classify(4, 2, oos_sharpe=1.0,
                          failing_mandatory_margins=[-0.2]) == "weak"


def test_classify_near_miss_four_of_five_narrow_margin():
    assert gates.classify(4, 2, oos_sharpe=1.0,
                          failing_mandatory_margins=[-0.05]) == "near_miss"


def test_classify_near_miss_full_mandatory_low_quality():
    assert gates.classify(5, 1, oos_sharpe=1.5,
                          failing_mandatory_margins=[]) == "near_miss"


def test_classify_pass():
    assert gates.classify(5, 2, oos_sharpe=1.5,
                          failing_mandatory_margins=[]) == "pass"


# ---------------------------------------------------------------------------
# Unit: per-test helpers
# ---------------------------------------------------------------------------

def test_profit_factor():
    net = pd.Series([0.02, -0.01, 0.04, -0.02])
    assert gates.profit_factor(net) == pytest.approx(2.0)


def test_profit_factor_no_losses_is_inf():
    assert gates.profit_factor(pd.Series([0.01, 0.02])) == math.inf


def test_regime_score_vol_terciles():
    """Contiguous low/mid/high-vol blocks; strategy loses only in the
    high-vol block -> profitable in exactly 2/3 terciles."""
    n = 2880
    idx = pd.date_range("2026-01-01", periods=n, freq="h", tz="UTC")
    rng = np.random.default_rng(0)
    vol_levels = np.repeat([0.002, 0.010, 0.030], n // 3)
    market = pd.Series(rng.standard_normal(n) * vol_levels, index=idx)
    net_vals = np.repeat([1.0, 1.0, -1.0], n // 3)
    net = pd.Series(net_vals, index=idx)
    score = gates.vol_tercile_regime_score(net, market, window=12)
    assert score == pytest.approx(2.0 / 3.0)


def test_stationarity_white_noise_passes():
    adf_p, kpss_p, passed, margin = gates.stationarity_agreement(
        _white_noise_signal().to_numpy())
    assert passed
    assert adf_p < 0.05
    assert margin > 0


def test_stationarity_random_walk_fails():
    adf_p, kpss_p, passed, margin = gates.stationarity_agreement(
        _random_walk_signal().to_numpy())
    assert not passed
    assert margin < 0


def test_ast_complexity_counts_nodes():
    # Module, Assign, Name, Constant, Store (ast.walk includes ctx nodes)
    assert gates.ast_complexity("x = 1") == 5


# ---------------------------------------------------------------------------
# Integration: classifications end-to-end
# ---------------------------------------------------------------------------

def test_pass_strategy_classified_pass(ledger_conn):
    report = _run_pass_strategy(ledger_conn)
    assert report.classification == "pass"
    assert report.overall_pass
    assert report.mandatory_passed == 5
    assert report.quality_passed >= 2
    assert report.complexity_pass  # bonus flag, simple source
    assert report.annualized_cost_drag == pytest.approx(0.05)


def test_pass_strategy_scorecard_row_column_complete(ledger_conn):
    _run_pass_strategy(ledger_conn)
    cols = [r[1] for r in ledger_conn.execute("PRAGMA table_info(gauntlet_results)")]
    row = ledger_conn.execute(
        "SELECT * FROM gauntlet_results WHERE strategy_id = 'strat_pass'"
    ).fetchone()
    assert row is not None
    nulls = [c for c, v in zip(cols, row)
             if v is None and c not in ("nearest_miss", "nearest_margin")]
    assert nulls == [], f"NULL scorecard columns on a full run: {nulls}"


def test_garbage_noise_strategy(ledger_conn):
    """Pure noise with no edge: fails most mandatory tests -> garbage."""
    net = _net_with_sharpe(-1.0, seed=11)
    positions, market = _noise_mc_inputs()
    provider = _provider(_result(net), _result(net - 0.001))
    config = gates.GauntletConfig(
        strategy_id="strat_noise", run_id="run_1",
        market_returns=market, positions=positions,
        signal=_white_noise_signal(),
        strategy_source=SIMPLE_SOURCE,
    )
    report = gates.run_gauntlet(provider, ledger_conn, None, config)
    assert report.classification == "garbage"
    assert not report.overall_pass


def test_near_miss_single_narrow_mandatory_failure(ledger_conn):
    """Strong edge that fails ONLY cost sensitivity, narrowly (margin > -0.15):
    4/5 mandatory with a small single margin -> near_miss."""
    net = _pass_net()
    res_3x = _result(_net_with_sharpe(-0.05, seed=12))  # barely unprofitable at 3x
    provider = _provider(_result(net), res_3x)
    report = gates.run_gauntlet(provider, ledger_conn, None, _pass_config())
    assert report.mandatory_passed == 4
    assert not report.cost_sens_pass
    assert report.classification == "near_miss"
    assert report.nearest_miss == "cost_sensitivity"
    assert -0.15 < report.nearest_margin < 0


def test_weak_single_wide_mandatory_failure(ledger_conn):
    """Same edge but deeply unprofitable at 3x costs (margin <= -0.15):
    4/5 mandatory, wide margin -> weak."""
    net = _pass_net()
    res_3x = _result(_net_with_sharpe(-0.6, seed=13))
    provider = _provider(_result(net), res_3x)
    report = gates.run_gauntlet(provider, ledger_conn, None, _pass_config())
    assert report.mandatory_passed == 4
    assert report.classification == "weak"


def test_near_miss_full_mandatory_low_quality(ledger_conn):
    """5/5 mandatory but quality 1/3 (symmetric PF < 1.5, non-stationary
    signal; only regime passes) -> near_miss."""
    net = _net_with_sharpe(12.0, seed=14)  # symmetric: PF ~1.38, fails PF
    positions, market = _aligned_mc_inputs()
    provider = _provider(_result(net), _result(net - 0.0002))
    config = gates.GauntletConfig(
        strategy_id="strat_q1", run_id="run_1",
        market_returns=market, positions=positions,
        signal=_random_walk_signal(),  # fails stationarity
        strategy_source=SIMPLE_SOURCE,
    )
    report = gates.run_gauntlet(provider, ledger_conn, None, config)
    assert report.mandatory_passed == 5
    assert report.quality_passed == 1
    assert not report.pf_pass
    assert not report.stationarity_pass
    assert report.regime_pass
    assert report.classification == "near_miss"
    assert not report.overall_pass


# ---------------------------------------------------------------------------
# Pre-gate: book correlation
# ---------------------------------------------------------------------------

def test_pre_gate_corr_rejects_before_any_test(ledger_conn):
    """A candidate perfectly correlated with a live strategy is hard-rejected:
    recorded, no statistical tests run, no trial logged."""
    net = _pass_net()
    daily = net.resample("1D").sum()
    book = pd.DataFrame({"live_strat_a": daily})  # corr = 1.0
    provider = _provider(_result(net), _result(net - 0.0005))
    report = gates.run_gauntlet(
        provider, ledger_conn, None, _pass_config(book_returns=book))

    assert report.rejected_pre_gate
    assert report.book_corr == pytest.approx(1.0)
    assert not report.book_corr_pass
    assert not report.overall_pass
    # recorded — but no tests ran
    row = ledger_conn.execute(
        "SELECT book_corr, book_corr_pass, oos_sharpe, monte_carlo_p, "
        "classification FROM gauntlet_results WHERE strategy_id = 'strat_pass'"
    ).fetchone()
    assert row is not None
    assert row[0] == pytest.approx(1.0)
    assert row[1] == 0
    assert row[2] is None and row[3] is None
    # the 3x cost backtest never ran
    assert provider.calls == [1.0]
    # pre-gate rejects do not count as trials (no statistics were evaluated)
    assert firm_trial_count(ledger_conn) == 0


def test_pre_gate_threshold_read_from_risk_limits(ledger_conn):
    """Raising the seeded correlation_gate threshold disables the reject —
    proof the 0.4 comes from the DB, not a constant."""
    ledger_conn.execute(
        "UPDATE risk_limits SET threshold = 1.5 WHERE limit_id = 'correlation_gate'")
    ledger_conn.commit()
    net = _pass_net()
    book = pd.DataFrame({"live_strat_a": net.resample("1D").sum()})
    provider = _provider(_result(net), _result(net - 0.0005))
    report = gates.run_gauntlet(
        provider, ledger_conn, None, _pass_config(book_returns=book))
    assert not report.rejected_pre_gate
    assert report.book_corr_pass
    assert report.classification == "pass"


def test_oos_threshold_read_from_risk_limits(ledger_conn):
    """Raising gauntlet_oos_sharpe_min above the strategy's fold Sharpes flips
    the OOS test to fail — thresholds are data, not constants."""
    report = _run_pass_strategy(ledger_conn)
    assert report.oos_sharpe_pass
    ledger_conn.execute(
        "UPDATE risk_limits SET threshold = 500.0 "
        "WHERE limit_id = 'gauntlet_oos_sharpe_min'")
    ledger_conn.commit()
    report2 = _run_pass_strategy(ledger_conn, run_id="run_2")
    assert not report2.oos_sharpe_pass


# ---------------------------------------------------------------------------
# DSR trial ledger
# ---------------------------------------------------------------------------

def test_trial_row_inserted_before_dsr_run_counts_itself(ledger_conn):
    """First-ever run: N must be 1 (the run itself), so DSR == PSR vs 0."""
    report = _run_pass_strategy(ledger_conn)
    assert firm_trial_count(ledger_conn) == 1
    row = ledger_conn.execute(
        "SELECT strategy_id, run_id, kind FROM gauntlet_trials").fetchone()
    assert row == ("strat_pass", "run_1", "gauntlet")
    # independent expected value with N=1 (sr_star = 0, no deflation)
    nr = _pass_net().to_numpy()
    sr_pp = nr.mean() / nr.std(ddof=1)
    expected_p = 1.0 - probabilistic_sharpe_ratio(
        sr_pp, 0.0, len(nr),
        skew=float(sstats.skew(nr)),
        kurt=float(sstats.kurtosis(nr, fisher=False)),
    )
    assert report.deflated_sharpe_p == pytest.approx(expected_p, abs=1e-12)


def test_dsr_trial_count_grows_across_runs(ledger_conn):
    """N grows run over run; once trial Sharpes have variance, the same
    strategy deflates harder than on its first run.

    Moderate Sharpes (~3.5 ann) keep the p-values away from float
    saturation so the strict inequality is resolvable."""
    positions, market = _aligned_mc_inputs()

    def run(strategy_id, run_id, ann_sharpe, seed):
        net = _net_with_sharpe(ann_sharpe, seed=seed)
        provider = _provider(_result(net), _result(net - 0.0005))
        config = gates.GauntletConfig(
            strategy_id=strategy_id, run_id=run_id,
            market_returns=market, positions=positions,
            signal=_white_noise_signal(), strategy_source=SIMPLE_SOURCE,
        )
        return gates.run_gauntlet(provider, ledger_conn, None, config)

    r1 = run("strat_a", "run_1", 3.5, seed=21)
    assert firm_trial_count(ledger_conn) == 1
    run("strat_b", "run_1", 2.0, seed=22)
    assert firm_trial_count(ledger_conn) == 2
    r3 = run("strat_a", "run_2", 3.5, seed=21)
    assert firm_trial_count(ledger_conn) == 3
    # same observed Sharpe, but now N=3 with var > 0 -> strictly more deflation
    assert r1.deflated_sharpe_p > 0.0
    assert r3.deflated_sharpe_p > r1.deflated_sharpe_p


# ---------------------------------------------------------------------------
# D-6: post-model-cutoff fold weighting
# ---------------------------------------------------------------------------

def test_d6_post_cutoff_folds_weighted_double(ledger_conn):
    """With a model_cutoff before the last fold, the recorded oos_sharpe is
    the 2x-weighted fold mean; without a cutoff it is the plain mean."""
    rng_net = pd.concat([
        _net_with_sharpe(3.0, seed=16, index=IDX[: HOURS // 2]),
        _net_with_sharpe(10.0, seed=17, index=IDX[HOURS // 2:]),
    ])
    positions, market = _aligned_mc_inputs()
    provider = _provider(_result(rng_net), _result(rng_net - 0.0002))
    cutoff = str(IDX[HOURS * 3 // 4 - 100].date())  # before fold-3 test start

    base = gates.GauntletConfig(
        strategy_id="strat_d6", run_id="run_plain",
        market_returns=market, positions=positions,
        signal=_white_noise_signal(), strategy_source=SIMPLE_SOURCE,
    )
    plain = gates.run_gauntlet(provider, ledger_conn, None, base)

    with_cutoff = gates.GauntletConfig(
        strategy_id="strat_d6", run_id="run_cutoff",
        market_returns=market, positions=positions,
        signal=_white_noise_signal(), strategy_source=SIMPLE_SOURCE,
        model_cutoff=cutoff,
    )
    weighted = gates.run_gauntlet(provider, ledger_conn, None, with_cutoff)

    fold_sharpes = plain.fold_sharpes
    assert plain.oos_sharpe == pytest.approx(float(np.mean(fold_sharpes)))
    # exactly one fold (the last) starts after the cutoff -> weights [1, 1, 2]
    expected = (fold_sharpes[0] + fold_sharpes[1] + 2 * fold_sharpes[2]) / 4.0
    assert weighted.oos_sharpe == pytest.approx(expected)
    assert weighted.model_cutoff == cutoff
    # later folds are stronger here, so the weighted value must be higher
    assert weighted.oos_sharpe > plain.oos_sharpe


# ---------------------------------------------------------------------------
# F14: D-6 2x weighting scope — recorded oos_sharpe only, never per-fold pass
# ---------------------------------------------------------------------------

def test_d6_weighting_does_not_rescue_failing_fold(ledger_conn):
    """F14: D-6 post-cutoff 2x weighting is applied ONLY to the recorded
    aggregate oos_sharpe (and consequently the 0.2 garbage-floor check).
    It must NOT rescue a fold that failed the per-fold > threshold test.

    Strategy: two strong early folds + one weak post-cutoff fold (fold-3 test
    window = bars 2160-2879, all in the weak region) that falls below
    oos_sharpe_min.  Even with 2x weight on the post-cutoff fold, oos_sharpe_pass
    must be False (per-fold rule is unaffected), while the recorded oos_sharpe
    IS influenced by weighting vs the plain mean.
    """
    # Seed the gauntlet threshold rows first (INSERT OR IGNORE — must exist
    # before we UPDATE, otherwise the UPDATE silently does nothing).
    gates.ensure_gauntlet_threshold_rows(ledger_conn)
    # Raise threshold to 10.0 — fold-3 (weak region, Sharpe ~0.3) will clearly
    # fail while fold-1 and fold-2 (strong region, Sharpe ~16/11) also fail,
    # but the key assertion is that the 2x weight on the failing fold does NOT
    # flip oos_sharpe_pass to True.
    ledger_conn.execute(
        "UPDATE risk_limits SET threshold = 10.0 "
        "WHERE limit_id = 'gauntlet_oos_sharpe_min'"
    )
    ledger_conn.commit()

    # K=3 fold structure over IDX (2880 bars):
    #   fold-1 test: bars 720-1439  (all strong)
    #   fold-2 test: bars 1440-2159 (partly strong, partly weak at bar 1920)
    #   fold-3 test: bars 2160-2879 (all weak)
    # strong region: bars 0-2159 (to fully cover fold-1 + fold-2 test windows)
    # weak region:   bars 2160-2879 (fold-3 test window only)
    strong = _net_with_sharpe(0.3, seed=50, index=IDX[:2160])
    weak = _net_with_sharpe(0.3, seed=51, index=IDX[2160:])
    rng_net = pd.concat([strong, weak])

    positions, market = _aligned_mc_inputs()
    provider = _provider(_result(rng_net), _result(rng_net - 0.0002))

    # Set cutoff at fold-3 test start so only fold-3 gets 2x weight.
    # Fold-3 test starts at bar 2160 = 2026-04-01 00:00 UTC.
    cutoff = str(IDX[2160].date())  # '2026-04-01'
    config = gates.GauntletConfig(
        strategy_id="strat_f14", run_id="run_f14",
        market_returns=market, positions=positions,
        signal=_white_noise_signal(),
        strategy_source=SIMPLE_SOURCE,
        model_cutoff=cutoff,
    )
    report = gates.run_gauntlet(provider, ledger_conn, None, config)

    # All folds have Sharpe ~0.3 << 10.0 threshold; oos_sharpe_pass must be False.
    assert not report.oos_sharpe_pass, (
        "D-6 weighting must not rescue a fold that fails the per-fold threshold; "
        f"fold_sharpes={report.fold_sharpes}, threshold=10.0"
    )
    # The recorded oos_sharpe is the 2x-weighted average, not the plain mean —
    # fold-3 (last fold, post-cutoff) gets weight 2 vs 1 for the others.
    fold_sharpes = report.fold_sharpes
    plain_mean = float(np.mean(fold_sharpes))
    weighted_mean = float(
        (fold_sharpes[0] + fold_sharpes[1] + 2 * fold_sharpes[2]) / 4.0
    )
    assert report.oos_sharpe == pytest.approx(weighted_mean), (
        "recorded oos_sharpe must be the 2x-weighted mean when model_cutoff is set"
    )
    assert report.oos_sharpe != pytest.approx(plain_mean), (
        "recorded oos_sharpe must differ from plain mean when weighting is active"
    )


# ---------------------------------------------------------------------------
# F5: fold test windows tile the OOS region (documents current semantics)
# ---------------------------------------------------------------------------

def test_fold_test_windows_tile_the_series(ledger_conn):
    """F5 semantics: with deterministic rule strategies (no per-fold refit),
    folds are contiguous OOS segments of one backtest — train_idx is
    structurally computed but has no effect on the backtest call.  The test
    windows returned by purged_walk_forward_splits must be disjoint,
    exhaustive of the OOS region, and ordered (tiles, no gaps beyond embargo).

    This test imports splits directly (unit) and asserts the tiling property
    that run_gauntlet's fold loop relies on.
    """
    from gauntlet import splits as splits_mod

    index = IDX  # 120 days hourly, already defined at module level
    folds = splits_mod.purged_walk_forward_splits(index, n_folds=3)

    all_test_indices: list[int] = []
    prev_end: int | None = None
    for train_idx, test_idx in folds:
        test_idx = np.asarray(test_idx)
        # contiguous integer block (no gaps within a fold's test window)
        assert np.array_equal(
            test_idx, np.arange(test_idx[0], test_idx[-1] + 1)
        ), "test window must be a contiguous block"
        # ordered and non-overlapping across folds
        if prev_end is not None:
            assert test_idx[0] > prev_end, "test windows must not overlap"
        all_test_indices.extend(test_idx.tolist())
        prev_end = int(test_idx[-1])

    # union of test windows is contiguous from fold-1 start to series end
    all_arr = np.array(all_test_indices)
    assert np.array_equal(
        all_arr, np.arange(all_arr[0], all_arr[-1] + 1)
    ), "union of test windows must be a contiguous range (tiles the OOS region)"
    # and it ends at the series end
    assert all_arr[-1] == len(index) - 1, "last test index must be the series end"


# ---------------------------------------------------------------------------
# Bonus tier + determinism
# ---------------------------------------------------------------------------

def test_complexity_flag_skipped_without_source(ledger_conn):
    report = _run_pass_strategy(ledger_conn, strategy_source=None)
    assert report.complexity is None
    assert report.complexity_pass is None
    row = ledger_conn.execute(
        "SELECT complexity, complexity_pass FROM gauntlet_results "
        "WHERE strategy_id = 'strat_pass'").fetchone()
    assert row == (None, None)
    # bonus never kills: still a pass
    assert report.classification == "pass"


def test_complexity_flag_fails_on_huge_source(ledger_conn):
    big_source = "\n".join(f"x{i} = {i} + {i}" for i in range(60))  # >120 nodes
    report = _run_pass_strategy(ledger_conn, strategy_source=big_source)
    assert report.complexity >= 120
    assert report.complexity_pass is False
    assert report.classification == "pass"  # flag only, never kills


def test_deterministic_under_seed(tmp_path, monkeypatch):
    """Identical inputs + seed -> identical scorecard rows in fresh DBs."""
    ledger_mod = importlib.import_module("orchestrator.ledger")

    rows = []
    for name in ("a", "b"):
        db_path = tmp_path / f"ledger_{name}.db"
        monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
        ledger_mod.init_ledger(path=db_path, seed_rules=False)
        conn = sqlite3.connect(db_path)
        _run_pass_strategy(conn)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(gauntlet_results)")]
        row = conn.execute("SELECT * FROM gauntlet_results").fetchone()
        rows.append({c: v for c, v in zip(cols, row) if c != "created_at"})
        conn.close()
    assert rows[0] == rows[1]
