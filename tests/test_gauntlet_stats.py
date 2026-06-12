"""Tests for gauntlet statistics (Phase 1 E2-E4).

Covers:
  (E2) gauntlet/splits.py — purged walk-forward splitter
  (E3) gauntlet/dsr.py    — Probabilistic + Deflated Sharpe Ratio
  (E4) gauntlet/mc.py     — permutation test + stationary block bootstrap

All reference values in the DSR tests were hand-computed via an independent
formula path (sigma_SR form + norm.sf instead of the module's z-stat +
norm.cdf form), with hardcoded literals checked against scipy.

Uses temp DBs only (tmp_path) — never touches firm/ledger.db.
"""
from __future__ import annotations

import math
import sqlite3

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from gauntlet.dsr import (
    deflated_sharpe_ratio,
    expected_max_sharpe,
    firm_trial_count,
    probabilistic_sharpe_ratio,
)
from gauntlet.mc import block_bootstrap_sharpe_ci, permutation_test
from gauntlet.splits import purged_walk_forward_splits

# ---------------------------------------------------------------------------
# E2: purged walk-forward splits
# ---------------------------------------------------------------------------

HOURS = 24 * 90  # 90 days of hourly data
INDEX = pd.date_range("2026-01-01", periods=HOURS, freq="h", tz="UTC")
EMBARGO = pd.Timedelta(hours=24)


def test_splits_default_k3():
    folds = purged_walk_forward_splits(INDEX)
    assert len(folds) == 3


def test_splits_no_train_test_overlap():
    for train_idx, test_idx in purged_walk_forward_splits(INDEX):
        assert len(np.intersect1d(train_idx, test_idx)) == 0


def test_splits_embargo_enforced():
    """No train sample falls within the embargo window before test start."""
    for train_idx, test_idx in purged_walk_forward_splits(INDEX):
        test_start = INDEX[test_idx].min()
        max_train_ts = INDEX[train_idx].max()
        assert max_train_ts <= test_start - EMBARGO, (
            f"train sample {max_train_ts} within embargo of test start {test_start}"
        )


def test_splits_custom_embargo_enforced():
    embargo = pd.Timedelta(hours=48)
    for train_idx, test_idx in purged_walk_forward_splits(INDEX, embargo=embargo):
        test_start = INDEX[test_idx].min()
        assert INDEX[train_idx].max() <= test_start - embargo


def test_splits_train_strictly_before_test():
    """Walk-forward: every train timestamp precedes every test timestamp."""
    for train_idx, test_idx in purged_walk_forward_splits(INDEX):
        assert INDEX[train_idx].max() < INDEX[test_idx].min()


def test_splits_test_windows_disjoint_and_ordered():
    folds = purged_walk_forward_splits(INDEX)
    prev_end = None
    for _, test_idx in folds:
        test_idx = np.asarray(test_idx)
        # contiguous block
        assert np.array_equal(test_idx, np.arange(test_idx[0], test_idx[-1] + 1))
        if prev_end is not None:
            assert test_idx[0] > prev_end, "test windows overlap or out of order"
        prev_end = test_idx[-1]


def test_splits_expanding_train():
    folds = purged_walk_forward_splits(INDEX)
    sizes = [len(train) for train, _ in folds]
    assert sizes == sorted(sizes) and sizes[0] < sizes[-1]


def test_splits_deterministic():
    a = purged_walk_forward_splits(INDEX)
    b = purged_walk_forward_splits(INDEX)
    for (tr_a, te_a), (tr_b, te_b) in zip(a, b):
        assert np.array_equal(tr_a, tr_b)
        assert np.array_equal(te_a, te_b)


def test_splits_unsorted_index_rejected():
    bad = INDEX[::-1]
    with pytest.raises(ValueError):
        purged_walk_forward_splits(bad)


def test_splits_too_short_rejected():
    tiny = pd.date_range("2026-01-01", periods=10, freq="h", tz="UTC")
    with pytest.raises(ValueError):
        purged_walk_forward_splits(tiny)


# ---------------------------------------------------------------------------
# E3: PSR / DSR
# ---------------------------------------------------------------------------


def test_psr_at_benchmark_large_n_is_half():
    """Literature sanity (Bailey & LdP 2014): SR == SR* => PSR = 0.5."""
    assert probabilistic_sharpe_ratio(0.5, 0.5, 10_000, 0.0, 3.0) == pytest.approx(0.5)


def test_psr_hand_computed_reference():
    """Hardcoded value from independent sigma_SR + norm.sf computation."""
    psr = probabilistic_sharpe_ratio(0.1, 0.05, 1000, -0.5, 4.0)
    assert psr == pytest.approx(0.9378267766290258, abs=1e-12)


def test_psr_hand_computed_reference_normal_case():
    """skew=0, kurt=3 reduces to (kurt-1)/4 = 1/2 adjustment only."""
    psr = probabilistic_sharpe_ratio(0.08, 0.0, 2000, 0.0, 3.0)
    assert psr == pytest.approx(0.9998222608431332, abs=1e-12)


def test_psr_independent_formula_path():
    """Recompute via sigma_SR form (algebraically independent code path)."""
    sr, sr_star, n, skew, kurt = 0.07, 0.02, 1500, 0.4, 5.5
    sigma_sr = math.sqrt((1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr) / (n - 1))
    expected = float(norm.sf((sr_star - sr) / sigma_sr))
    assert probabilistic_sharpe_ratio(sr, sr_star, n, skew, kurt) == pytest.approx(
        expected, abs=1e-12
    )


def test_psr_excess_kurtosis_lowers_psr():
    """Fat tails (kurt > 3) widen sigma_SR and lower PSR for SR > SR*."""
    base = probabilistic_sharpe_ratio(0.1, 0.0, 1000, 0.0, 3.0)
    fat = probabilistic_sharpe_ratio(0.1, 0.0, 1000, 0.0, 8.0)
    assert fat < base


def test_psr_negative_skew_lowers_psr():
    base = probabilistic_sharpe_ratio(0.1, 0.0, 1000, 0.0, 3.0)
    skewed = probabilistic_sharpe_ratio(0.1, 0.0, 1000, -1.0, 3.0)
    assert skewed < base


def test_psr_more_observations_raises_confidence():
    lo = probabilistic_sharpe_ratio(0.05, 0.0, 200, 0.0, 3.0)
    hi = probabilistic_sharpe_ratio(0.05, 0.0, 5000, 0.0, 3.0)
    assert hi > lo


def test_psr_requires_two_observations():
    with pytest.raises(ValueError):
        probabilistic_sharpe_ratio(0.1, 0.0, 1, 0.0, 3.0)


def test_expected_max_sharpe_hand_computed_reference():
    """Hardcoded from independent computation: N=100, var=0.25."""
    assert expected_max_sharpe(100, 0.25) == pytest.approx(
        1.2653014466008423, abs=1e-12
    )


def test_expected_max_sharpe_formula_independent_path():
    n_trials, var = 37, 0.04
    g = float(np.euler_gamma)
    expected = math.sqrt(var) * (
        (1.0 - g) * norm.ppf(1.0 - 1.0 / n_trials)
        + g * norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    )
    assert expected_max_sharpe(n_trials, var) == pytest.approx(expected, abs=1e-12)


def test_expected_max_sharpe_increasing_in_trials():
    vals = [expected_max_sharpe(n, 0.25) for n in (2, 10, 100, 1000)]
    assert vals == sorted(vals) and vals[0] < vals[-1]


def test_expected_max_sharpe_single_trial_is_zero():
    """N=1: no selection effect, no deflation."""
    assert expected_max_sharpe(1, 0.25) == 0.0


def test_dsr_decreasing_in_trial_count():
    """More firm-wide trials => higher hurdle => lower DSR."""
    kw = dict(n_obs=2000, skew=0.0, kurt=3.0, var_trials=0.05)
    d10 = deflated_sharpe_ratio(0.15, n_trials=10, **kw)
    d100 = deflated_sharpe_ratio(0.15, n_trials=100, **kw)
    d1000 = deflated_sharpe_ratio(0.15, n_trials=1000, **kw)
    assert d10 > d100 > d1000


def test_dsr_is_psr_at_expected_max():
    """DSR is PSR evaluated at SR* = E[max SR over N trials]."""
    sr, n_obs, skew, kurt, n_trials, var = 0.12, 1800, -0.2, 4.2, 50, 0.03
    sr_star = expected_max_sharpe(n_trials, var)
    assert deflated_sharpe_ratio(
        sr, n_trials=n_trials, var_trials=var, n_obs=n_obs, skew=skew, kurt=kurt
    ) == pytest.approx(
        probabilistic_sharpe_ratio(sr, sr_star, n_obs, skew, kurt), abs=1e-12
    )


def test_dsr_single_trial_equals_psr_vs_zero():
    sr, n_obs = 0.1, 1000
    assert deflated_sharpe_ratio(
        sr, n_trials=1, var_trials=0.05, n_obs=n_obs, skew=0.0, kurt=3.0
    ) == pytest.approx(probabilistic_sharpe_ratio(sr, 0.0, n_obs, 0.0, 3.0))


# ---------------------------------------------------------------------------
# E3: firm-wide trial count from gauntlet_trials
# ---------------------------------------------------------------------------

_TRIALS_DDL = """
CREATE TABLE IF NOT EXISTS gauntlet_trials (
    trial_id    TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    run_id      TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK(kind IN ('gauntlet', 'backtest', 'variation')),
    sharpe      REAL,
    created_at  TEXT NOT NULL
)
"""


@pytest.fixture
def trials_conn(tmp_path):
    conn = sqlite3.connect(tmp_path / "ledger_test.db")
    conn.execute(_TRIALS_DDL)
    conn.commit()
    yield conn
    conn.close()


def test_firm_trial_count_empty(trials_conn):
    assert firm_trial_count(trials_conn) == 0


def test_firm_trial_count_counts_all_kinds(trials_conn):
    rows = [
        ("t1", "s1", "r1", "gauntlet", 1.2, "2026-06-01T00:00:00"),
        ("t2", "s1", "r2", "backtest", 0.8, "2026-06-01T01:00:00"),
        ("t3", "s2", "r3", "variation", -0.1, "2026-06-02T00:00:00"),
        ("t4", "s3", "r4", "backtest", None, "2026-06-03T00:00:00"),
    ]
    trials_conn.executemany(
        "INSERT INTO gauntlet_trials VALUES (?, ?, ?, ?, ?, ?)", rows
    )
    trials_conn.commit()
    assert firm_trial_count(trials_conn) == 4


# ---------------------------------------------------------------------------
# E4: Monte Carlo — permutation test
# ---------------------------------------------------------------------------

N_OBS = 720  # 30 days hourly


def _noise_returns(seed: int) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, 0.01, N_OBS)


def test_permutation_p_in_unit_interval():
    rets = _noise_returns(7)
    positions = np.sign(np.random.default_rng(8).normal(size=N_OBS))
    p = permutation_test(positions, rets, n_shuffles=200, seed=0)
    assert 0.0 <= p <= 1.0


def test_permutation_deterministic_under_seed():
    rets = _noise_returns(11)
    positions = np.sign(np.random.default_rng(12).normal(size=N_OBS))
    p1 = permutation_test(positions, rets, n_shuffles=300, seed=42)
    p2 = permutation_test(positions, rets, n_shuffles=300, seed=42)
    assert p1 == p2


def test_permutation_seed_changes_draws():
    rets = _noise_returns(13)
    positions = np.sign(np.random.default_rng(14).normal(size=N_OBS))
    p1 = permutation_test(positions, rets, n_shuffles=300, seed=1)
    p2 = permutation_test(positions, rets, n_shuffles=300, seed=2)
    assert p1 != p2


def test_permutation_strong_signal_low_p():
    """Positions perfectly aligned with return sign => Sharpe is real, p < 0.05.

    Uses the contract's full 1000 shuffles.
    """
    rets = _noise_returns(21)
    positions = np.sign(rets)  # oracle alignment
    p = permutation_test(positions, rets, n_shuffles=1000, seed=0)
    assert p < 0.05


def test_permutation_noise_signal_high_p():
    """Positions independent of returns => no edge, p comfortably above 0.05."""
    rets = _noise_returns(31)
    positions = np.sign(np.random.default_rng(99).normal(size=N_OBS))
    p = permutation_test(positions, rets, n_shuffles=1000, seed=0)
    assert p > 0.05


def test_permutation_length_mismatch_rejected():
    with pytest.raises(ValueError):
        permutation_test(np.ones(10), np.ones(11), n_shuffles=10, seed=0)


def test_permutation_is_sole_mandatory_mc_gate():
    """F6: block_bootstrap_sharpe_ci is a diagnostic, NOT a mandatory gate.

    The mc.py docstring formerly labeled it as gauntlet test (b); only the
    permutation test is Mandatory-2.  Assert the docstring no longer claims
    bootstrap is a gate, and that permutation_test is callable as the sole
    mandatory MC path.
    """
    from gauntlet import mc as mc_mod
    # The module docstring must NOT claim block bootstrap is a gauntlet test gate.
    # It may describe it as a diagnostic.  Checking for the old misleading label:
    assert "(b)" not in mc_mod.__doc__ or "diagnostic" in mc_mod.__doc__, (
        "mc.py docstring still labels block_bootstrap_sharpe_ci as gauntlet test (b); "
        "it should be described as a diagnostic only"
    )
    # permutation_test must be importable and callable as the sole mandatory gate
    p = permutation_test(np.ones(10) * 0.5, np.ones(10) * 0.01, n_shuffles=5, seed=0)
    assert 0.0 < p <= 1.0


def test_permutation_p_floor_nonzero_for_oracle_positions():
    """F4: p-value must be strictly > 0 for any n_shuffles (Phipson & Smyth 2010).

    Oracle positions (sign == sign of returns) guarantee all n_shuffles have
    Sharpe strictly below observed, so hits==0 and the old formula returns
    exactly 0.0.  The corrected formula (hits+1)/(n_shuffles+1) returns
    1/(n_shuffles+1) > 0.
    """
    rets = _noise_returns(21)
    positions = np.sign(rets)  # oracle: Sharpe > all permutations
    p = permutation_test(positions, rets, n_shuffles=1000, seed=0)
    assert p > 0.0, f"p-value must have floor 1/(n+1), got {p}"


# ---------------------------------------------------------------------------
# E4: Monte Carlo — stationary block bootstrap
# ---------------------------------------------------------------------------


def test_bootstrap_deterministic_under_seed():
    rets = _noise_returns(41) + 0.002
    a = block_bootstrap_sharpe_ci(rets, n_reps=300, seed=7)
    b = block_bootstrap_sharpe_ci(rets, n_reps=300, seed=7)
    assert a == b


def test_bootstrap_ci_ordering_and_p_range():
    rets = _noise_returns(43)
    ci_low, ci_high, p_le_0 = block_bootstrap_sharpe_ci(rets, n_reps=300, seed=3)
    assert ci_low <= ci_high
    assert 0.0 <= p_le_0 <= 1.0


def test_bootstrap_strong_drift_low_p():
    """Strong positive drift: CI excludes 0 and P(SR<=0) is tiny."""
    rng = np.random.default_rng(47)
    rets = rng.normal(0.005, 0.01, N_OBS)  # per-hour SR = 0.5
    ci_low, ci_high, p_le_0 = block_bootstrap_sharpe_ci(rets, n_reps=1000, seed=5)
    assert ci_low > 0.0
    assert p_le_0 < 0.05


def test_bootstrap_pure_noise_ci_straddles_zero():
    rets = _noise_returns(53)
    rets = rets - rets.mean()  # exactly zero-mean noise
    ci_low, ci_high, p_le_0 = block_bootstrap_sharpe_ci(rets, n_reps=1000, seed=5)
    assert ci_low < 0.0 < ci_high
    assert p_le_0 > 0.05
