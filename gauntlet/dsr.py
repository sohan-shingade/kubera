"""gauntlet.dsr — Probabilistic and Deflated Sharpe Ratio (Phase 1 E3).

Closed forms from Bailey & López de Prado, "The Deflated Sharpe Ratio:
Correcting for Selection Bias, Backtest Overfitting and Non-Normality" (2014):

  PSR(SR*) = Phi[ (SR - SR*) * sqrt(n - 1)
                  / sqrt(1 - skew*SR + (kurt - 1)/4 * SR^2) ]

  DSR = PSR evaluated at SR* = E[max SR over N independent trials]:
  E[max] ~= sqrt(Var[trial SRs]) * ( (1 - gamma) * Phi^-1(1 - 1/N)
                                     + gamma * Phi^-1(1 - 1/(N*e)) )
  with gamma = Euler-Mascheroni constant.

All Sharpe ratios here are per-period (same frequency as n_obs); kurt is
raw (non-excess) kurtosis, normal = 3. The firm-wide trial count N comes
from the gauntlet_trials ledger table — every backtest/gauntlet/variation
run ever logged — never a hardcoded constant.
"""
from __future__ import annotations

import math
import sqlite3

import numpy as np
from scipy.stats import norm

EULER_GAMMA = float(np.euler_gamma)


def probabilistic_sharpe_ratio(
    sharpe: float,
    sharpe_benchmark: float,
    n_obs: int,
    skew: float = 0.0,
    kurt: float = 3.0,
) -> float:
    """P[true SR > sharpe_benchmark | observed sharpe], non-normality adjusted.

    ``kurt`` is raw kurtosis (normal = 3). Returns a probability in [0, 1].
    """
    if n_obs < 2:
        raise ValueError(f"n_obs must be >= 2, got {n_obs}")
    variance_adj = 1.0 - skew * sharpe + (kurt - 1.0) / 4.0 * sharpe**2
    if variance_adj <= 0.0:
        raise ValueError(
            f"non-positive SR variance adjustment ({variance_adj:.6g}); "
            f"skew={skew}, kurt={kurt}, sharpe={sharpe} are inconsistent"
        )
    z = (sharpe - sharpe_benchmark) * math.sqrt(n_obs - 1) / math.sqrt(variance_adj)
    return float(norm.cdf(z))


def expected_max_sharpe(n_trials: int, var_trials: float) -> float:
    """E[max SR] over ``n_trials`` independent trials with SR variance ``var_trials``.

    N = 1 has no selection effect: returns 0.0 (no deflation hurdle).
    """
    if n_trials < 1:
        raise ValueError(f"n_trials must be >= 1, got {n_trials}")
    if var_trials < 0.0:
        raise ValueError(f"var_trials must be >= 0, got {var_trials}")
    if n_trials == 1:
        return 0.0
    return float(
        math.sqrt(var_trials)
        * (
            (1.0 - EULER_GAMMA) * norm.ppf(1.0 - 1.0 / n_trials)
            + EULER_GAMMA * norm.ppf(1.0 - 1.0 / (n_trials * math.e))
        )
    )


def deflated_sharpe_ratio(
    sharpe: float,
    *,
    n_trials: int,
    var_trials: float,
    n_obs: int,
    skew: float = 0.0,
    kurt: float = 3.0,
) -> float:
    """PSR deflated by the expected max Sharpe across ``n_trials`` trials.

    Passes the gauntlet DSR test when the result (a probability) > 0.95,
    i.e. p < 0.05 that the SR is a multiple-testing artifact.
    """
    sr_star = expected_max_sharpe(n_trials, var_trials)
    return probabilistic_sharpe_ratio(sharpe, sr_star, n_obs, skew, kurt)


def firm_trial_count(conn: sqlite3.Connection) -> int:
    """Firm-wide cumulative trial count N from the gauntlet_trials table."""
    row = conn.execute("SELECT COUNT(*) FROM gauntlet_trials").fetchone()
    return int(row[0])
