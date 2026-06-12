"""gauntlet.mc — Monte Carlo significance tests (Phase 1 E4).

Mandatory gate (Mandatory-2 per KUBERA_V2_DESIGN.md §4 tier table):

  permutation test: shuffle the asset returns under the strategy's positions
      n times; p = fraction of shuffles whose Sharpe is >= the observed Sharpe.
      Shuffling breaks the position/return alignment while preserving the
      return distribution — if the strategy has no real timing edge, the
      observed Sharpe is unexceptional among permutations.  This is the sole
      MC gate wired into run_gauntlet.

Diagnostic (not a gate — available to reports and offline analysis):

  block_bootstrap_sharpe_ci: stationary block bootstrap CI on the Sharpe
      ratio via arch.bootstrap.StationaryBootstrap (Politis & Romano), mean
      block length ~24 bars for hourly data to preserve intraday dependence.
      Useful for uncertainty quantification in reports; it is NOT called by
      run_gauntlet and does NOT gate strategy promotion.

Sharpe ratios are per-period (mean/std, ddof=1) — annualization is a
monotone transform and does not affect p-values or CI coverage.
"""
from __future__ import annotations

import numpy as np
from arch.bootstrap import StationaryBootstrap

DEFAULT_BLOCK_SIZE = 24  # mean block length, ~1 day of hourly bars


def _sharpe(returns: np.ndarray) -> float:
    """Per-period Sharpe (mean/std, ddof=1); 0.0 for degenerate series."""
    returns = np.asarray(returns, dtype=float)
    std = returns.std(ddof=1)
    if std == 0.0 or not np.isfinite(std):
        return 0.0
    return float(returns.mean() / std)


def permutation_test(
    positions: np.ndarray,
    asset_returns: np.ndarray,
    n_shuffles: int = 1000,
    seed: int = 0,
) -> float:
    """Permutation-test p-value for the strategy Sharpe.

    Strategy returns = positions * asset_returns (element-wise, aligned).
    Each shuffle permutes ``asset_returns`` against fixed ``positions`` and
    recomputes the Sharpe; p = fraction of shuffles with Sharpe >= observed.
    Deterministic for a fixed ``seed``.
    """
    positions = np.asarray(positions, dtype=float)
    asset_returns = np.asarray(asset_returns, dtype=float)
    if positions.shape != asset_returns.shape:
        raise ValueError(
            f"positions/asset_returns length mismatch: "
            f"{positions.shape} vs {asset_returns.shape}"
        )
    if n_shuffles < 1:
        raise ValueError(f"n_shuffles must be >= 1, got {n_shuffles}")

    observed = _sharpe(positions * asset_returns)
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(n_shuffles):
        shuffled = rng.permutation(asset_returns)
        if _sharpe(positions * shuffled) >= observed:
            hits += 1
    # +1 correction per Phipson & Smyth 2010: the observed value is itself
    # one draw from the null, so the minimum possible p-value is 1/(n+1),
    # never the invalid exact zero.
    return (hits + 1) / (n_shuffles + 1)


def block_bootstrap_sharpe_ci(
    returns: np.ndarray,
    n_reps: int = 1000,
    block_size: int = DEFAULT_BLOCK_SIZE,
    confidence: float = 0.95,
    seed: int = 0,
) -> tuple[float, float, float]:
    """Stationary block bootstrap CI for the per-period Sharpe ratio.

    Returns ``(ci_low, ci_high, p_sharpe_le_0)`` where the CI is the
    percentile interval at ``confidence`` and ``p_sharpe_le_0`` is the
    fraction of bootstrap replications with Sharpe <= 0. Deterministic for
    a fixed ``seed``.
    """
    returns = np.asarray(returns, dtype=float)
    if len(returns) < 2:
        raise ValueError(f"need >= 2 returns, got {len(returns)}")
    if not 0.0 < confidence < 1.0:
        raise ValueError(f"confidence must be in (0, 1), got {confidence}")

    bs = StationaryBootstrap(block_size, returns, seed=seed)
    stats = bs.apply(lambda data: np.array([_sharpe(data)]), n_reps).ravel()

    alpha = (1.0 - confidence) / 2.0
    ci_low, ci_high = np.quantile(stats, [alpha, 1.0 - alpha])
    p_le_0 = float(np.mean(stats <= 0.0))
    return float(ci_low), float(ci_high), p_le_0
