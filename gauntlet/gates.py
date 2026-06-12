"""gauntlet.gates — tiered gauntlet gates + scorecard (Phase 1 E5).

Orchestrates the statistical gauntlet per KUBERA_V2_DESIGN.md §4 (tier table)
and §3b Fix 2/Fix 5 (scorecard + CANONICAL classification):

  Pre-gate   book correlation: pairwise corr of the candidate's daily backtest
             returns vs every live/paper strategy's daily returns; > threshold
             (risk_limits 'correlation_gate', 0.4) = hard reject — recorded in
             gauntlet_results, NO statistical tests run, no trial logged.
  Mandatory  5/5: OOS Sharpe > 0.8 per purged walk-forward fold (K=3, net of
             the full cost model), MC permutation p < 0.05 (1000 shuffles),
             max drawdown < 20%, profitable at 3x modeled costs, Deflated
             Sharpe p < 0.05 with firm-wide N from gauntlet_trials.
  Quality    2/3: profit factor > 1.5; vol-tercile regime robustness
             (profitable in >= 2/3 realized-vol-percentile terciles of the
             window); ADF (autolag BIC) + KPSS stationarity agreement on the
             signal series.
  Bonus      complexity flag: AST node count < 120 on the strategy source
             (flag only — never kills; skipped when no source is supplied).

Every test threshold is read from the risk_limits table (correlation_gate and
strategy_max_drawdown are seeded by orchestrator.seeds; the gauntlet_* rows
are inserted here with INSERT OR IGNORE so operator UPDATEs — e.g. via
`kub gauntlet threshold` — survive). Margins are (value - threshold) in the
metric's own units with sign normalized so positive = passed-by (for p-value
tests the margin is threshold - p).

D-6 "Profit Mirage" (arXiv 2510.07920): when the strategy carries a
model_cutoff (authoring model's knowledge cutoff), the recorded aggregate
oos_sharpe is the fold-Sharpe mean with post-cutoff folds weighted 2x — a
fold counts as post-cutoff when its test window STARTS at/after the cutoff.
The per-fold > threshold pass rule is unchanged (weighting cannot rescue a
failing fold).  Scope: D-6 weighting affects ONLY the recorded oos_sharpe
field and the garbage-floor check in classify(); it is not a gate and does
not change any per-fold pass/fail decision.  The cutoff used is recorded on
the report.

The classification constants (mandatory < 3/5, OOS Sharpe floor 0.2,
near-miss margin -0.15, quality 2/3) are part of the CANONICAL table in
§3b Fix 5 — classification rules, not operator-tunable test thresholds.

Each run INSERTs one gauntlet_trials row BEFORE computing DSR: the run
counts itself in the firm-wide trial count N.
"""
from __future__ import annotations

import ast
import math
import sqlite3
import uuid
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import numpy as np
import pandas as pd
from scipy import stats as sstats
from statsmodels.tsa.stattools import adfuller, kpss

from gauntlet import dsr as dsr_mod
from gauntlet import mc as mc_mod
from gauntlet import splits as splits_mod
from gauntlet.engine import HOURS_PER_YEAR, BacktestResult

# Canonical classification constants (§3b Fix 5 table — rules, not thresholds)
GARBAGE_MIN_MANDATORY = 3
GARBAGE_OOS_SHARPE_FLOOR = 0.2
NEAR_MISS_MARGIN = -0.15
QUALITY_REQUIRED = 2
MANDATORY_TOTAL = 5

# risk_limits rows owned by the gauntlet (INSERT OR IGNORE: operator edits
# survive).  correlation_gate / strategy_max_drawdown come from
# orchestrator.seeds.  Values cite the §4 tier table.
_GAUNTLET_LIMIT_DEFAULTS = [
    ("gauntlet_oos_sharpe_min", "strategy", "oos_sharpe_per_fold", 0.8),
    ("gauntlet_mc_p_max", "strategy", "monte_carlo_permutation_p", 0.05),
    ("gauntlet_cost_multiplier", "strategy", "cost_sensitivity_multiplier", 3.0),
    ("gauntlet_dsr_p_max", "strategy", "deflated_sharpe_p", 0.05),
    ("gauntlet_pf_min", "strategy", "profit_factor", 1.5),
    ("gauntlet_regime_min_frac", "strategy", "vol_tercile_profitable_frac", 2.0 / 3.0),
    ("gauntlet_stationarity_p_max", "strategy", "adf_kpss_agreement_p", 0.05),
    ("gauntlet_complexity_max_nodes", "strategy", "ast_node_count", 120.0),
]

ReturnsProvider = Callable[[sqlite3.Connection | None, float], BacktestResult]


@dataclass
class GauntletConfig:
    """Inputs for one gauntlet run (everything the provider doesn't supply).

    market_returns/positions are the aligned series the MC permutation test
    shuffles (positions x market_returns = the strategy's timing edge);
    market_returns also drives the realized-vol terciles for the regime test.
    signal is the raw signal series for the ADF+KPSS stationarity pair.
    book_returns is the injected daily-returns matrix (one column per
    live/paper strategy) for the pre-gate correlation check.

    n_folds / embargo: Phase 1 semantics — folds slice a single pre-computed
    backtest into K contiguous OOS windows; embargo enforces a gap within the
    fold index arithmetic.  With deterministic rule providers these have no
    effect on the backtest returns themselves.  In Phase 2, when fitted
    strategies refit on train_idx inside the provider, embargo will prevent
    look-ahead leakage and becomes operationally significant.
    """

    strategy_id: str
    run_id: str
    market_returns: pd.Series
    positions: pd.Series
    signal: pd.Series
    book_returns: pd.DataFrame | None = None
    strategy_source: str | None = None
    model_cutoff: str | None = None  # ISO date (D-6)
    n_folds: int = 3
    embargo: pd.Timedelta = splits_mod.DEFAULT_EMBARGO
    n_shuffles: int = 1000
    seed: int = 0
    vol_window: int = 24


@dataclass
class GauntletReport:
    """Full scorecard for one run — mirrors the gauntlet_results row plus
    per-test margins, fold Sharpes and the D-6 cutoff used."""

    strategy_id: str
    run_id: str
    rejected_pre_gate: bool
    book_corr: float | None
    book_corr_pass: bool
    oos_sharpe: float | None = None
    oos_sharpe_pass: bool | None = None
    oos_sharpe_margin: float | None = None
    fold_sharpes: list[float] = field(default_factory=list)
    monte_carlo_p: float | None = None
    monte_carlo_pass: bool | None = None
    max_drawdown: float | None = None
    max_dd_pass: bool | None = None
    cost_sens_sharpe: float | None = None
    cost_sens_pass: bool | None = None
    deflated_sharpe_p: float | None = None
    dsr_pass: bool | None = None
    profit_factor: float | None = None
    pf_pass: bool | None = None
    regime_score: float | None = None
    regime_pass: bool | None = None
    stationarity_p: float | None = None
    stationarity_pass: bool | None = None
    complexity: int | None = None
    complexity_pass: bool | None = None
    annualized_cost_drag: float | None = None
    mandatory_passed: int = 0
    quality_passed: int = 0
    tests_passed: int = 0
    overall_pass: bool = False
    nearest_miss: str | None = None
    nearest_margin: float | None = None
    classification: str | None = None
    margins: dict[str, float] = field(default_factory=dict)
    model_cutoff: str | None = None
    created_at: str = ""


# ---------------------------------------------------------------------------
# Thresholds (risk_limits — data, never constants)
# ---------------------------------------------------------------------------

def ensure_gauntlet_threshold_rows(conn: sqlite3.Connection) -> None:
    """Seed the gauntlet-owned risk_limits rows (idempotent)."""
    for limit_id, scope, metric, threshold in _GAUNTLET_LIMIT_DEFAULTS:
        conn.execute(
            "INSERT OR IGNORE INTO risk_limits "
            "(limit_id, scope, metric, threshold, action, recovery, enabled) "
            "VALUES (?, ?, ?, ?, 'reject', 'operator threshold review', 1)",
            (limit_id, scope, metric, threshold),
        )
    conn.commit()


def _load_threshold(conn: sqlite3.Connection, limit_id: str) -> float:
    row = conn.execute(
        "SELECT threshold FROM risk_limits WHERE limit_id = ?", (limit_id,)
    ).fetchone()
    if row is None:
        raise ValueError(f"missing risk_limits row {limit_id!r}")
    return float(row[0])


# ---------------------------------------------------------------------------
# Per-test helpers (pure, unit-testable)
# ---------------------------------------------------------------------------

def profit_factor(net: pd.Series) -> float:
    """Gross wins / gross losses on the net return series (inf if no losses)."""
    arr = np.asarray(net, dtype=float)
    wins = float(arr[arr > 0].sum())
    losses = float(-arr[arr < 0].sum())
    if losses == 0.0:
        return math.inf
    return wins / losses


def vol_tercile_regime_score(
    net: pd.Series, market_returns: pd.Series, window: int = 24
) -> float:
    """Fraction of realized-vol-percentile terciles in which the strategy is
    profitable (§4 test #7 — test-only discretization, audit C5/C3).

    Rolling-std vol of ``market_returns`` is percentile-ranked over the
    window; bars are bucketed into terciles; a tercile is profitable when the
    strategy's net return sums positive within it.
    """
    vol = market_returns.rolling(window).std().dropna()
    common = net.index.intersection(vol.index)
    if len(common) < 3:
        raise ValueError("insufficient overlap between net returns and vol series")
    vol = vol.loc[common]
    aligned = net.loc[common]
    pct = vol.rank(pct=True)
    buckets = [
        pct <= 1.0 / 3.0,
        (pct > 1.0 / 3.0) & (pct <= 2.0 / 3.0),
        pct > 2.0 / 3.0,
    ]
    profitable = sum(1 for b in buckets if float(aligned[b].sum()) > 0.0)
    return profitable / 3.0


def stationarity_agreement(
    signal: np.ndarray, p_max: float = 0.05
) -> tuple[float, float, bool, float]:
    """ADF (autolag BIC) + KPSS agreement on the signal series (§4 test #8).

    Stationary verdict requires BOTH: ADF rejects a unit root (p < p_max) AND
    KPSS fails to reject stationarity (p > p_max).  Returns
    (adf_p, kpss_p, passed, margin); margin is p_max - adf_p when KPSS
    agrees, else the (negative) distance of whichever test broke agreement.
    """
    x = np.asarray(signal, dtype=float)
    adf_p = float(adfuller(x, autolag="BIC")[1])
    with warnings.catch_warnings():
        # statsmodels warns when the KPSS p-value hits its lookup-table bounds
        warnings.simplefilter("ignore")
        kpss_p = float(kpss(x, regression="c", nlags="auto")[1])
    adf_stationary = adf_p < p_max
    kpss_stationary = kpss_p > p_max
    passed = adf_stationary and kpss_stationary
    if kpss_stationary:
        margin = p_max - adf_p
    else:
        margin = min(p_max - adf_p, kpss_p - p_max)
    return adf_p, kpss_p, passed, margin


def ast_complexity(source: str) -> int:
    """AST node count of the strategy source (§4 test #9, bonus flag)."""
    return sum(1 for _ in ast.walk(ast.parse(source)))


def classify(
    mandatory_passed: int,
    quality_passed: int,
    oos_sharpe: float,
    failing_mandatory_margins: list[float],
) -> str:
    """CANONICAL classification (§3b Fix 5 table).

    garbage   : mandatory < 3/5 OR oos_sharpe < 0.2
    weak      : mandatory 3-4/5 with failing margin <= -0.15
    near_miss : (mandatory 4/5, single failing margin > -0.15)
                OR (mandatory 5/5 AND quality < 2/3)
    pass      : mandatory 5/5 AND quality >= 2/3
    """
    if mandatory_passed < GARBAGE_MIN_MANDATORY or oos_sharpe < GARBAGE_OOS_SHARPE_FLOOR:
        return "garbage"
    if mandatory_passed == MANDATORY_TOTAL:
        return "pass" if quality_passed >= QUALITY_REQUIRED else "near_miss"
    if (
        mandatory_passed == MANDATORY_TOTAL - 1
        and len(failing_mandatory_margins) == 1
        and failing_mandatory_margins[0] > NEAR_MISS_MARGIN
    ):
        return "near_miss"
    return "weak"


def _ensure_datetime_index(series: pd.Series) -> pd.Series:
    """Engine series may be indexed by epoch-ms ints (market_data grid);
    splits/resampling need a DatetimeIndex."""
    if isinstance(series.index, pd.DatetimeIndex):
        return series
    return pd.Series(
        series.to_numpy(),
        index=pd.to_datetime(series.index, unit="ms", utc=True),
    )


def _annualized_sharpe(arr: np.ndarray) -> float:
    sd = arr.std(ddof=1) if len(arr) > 1 else 0.0
    if sd <= 0 or not np.isfinite(sd):
        return 0.0
    return float(arr.mean() / sd * math.sqrt(HOURS_PER_YEAR))


def _max_book_corr(
    daily: pd.Series, book_returns: pd.DataFrame
) -> float | None:
    """Max pairwise Pearson corr of the candidate's daily returns vs each
    live/paper strategy column (None when nothing aligns)."""
    best: float | None = None
    for col in book_returns.columns:
        pair = pd.concat([daily, book_returns[col]], axis=1, join="inner").dropna()
        if len(pair) < 3:
            continue
        c = float(pair.iloc[:, 0].corr(pair.iloc[:, 1]))
        if np.isnan(c):
            continue
        if best is None or c > best:
            best = c
    return best


# ---------------------------------------------------------------------------
# Scorecard persistence
# ---------------------------------------------------------------------------

_RESULT_COLUMNS = (
    "strategy_id", "run_id",
    "oos_sharpe", "oos_sharpe_pass", "oos_sharpe_margin",
    "monte_carlo_p", "monte_carlo_pass",
    "max_drawdown", "max_dd_pass",
    "cost_sens_sharpe", "cost_sens_pass",
    "deflated_sharpe_p", "dsr_pass",
    "book_corr", "book_corr_pass",
    "profit_factor", "pf_pass",
    "regime_score", "regime_pass",
    "stationarity_p", "stationarity_pass",
    "complexity", "complexity_pass",
    "annualized_cost_drag",
    "mandatory_passed", "quality_passed", "tests_passed",
    "overall_pass", "nearest_miss", "nearest_margin",
    "classification", "created_at",
)


def _write_scorecard(conn: sqlite3.Connection, report: GauntletReport) -> None:
    values = {
        "strategy_id": report.strategy_id,
        "run_id": report.run_id,
        "oos_sharpe": report.oos_sharpe,
        "oos_sharpe_pass": _b(report.oos_sharpe_pass),
        "oos_sharpe_margin": report.oos_sharpe_margin,
        "monte_carlo_p": report.monte_carlo_p,
        "monte_carlo_pass": _b(report.monte_carlo_pass),
        "max_drawdown": report.max_drawdown,
        "max_dd_pass": _b(report.max_dd_pass),
        "cost_sens_sharpe": report.cost_sens_sharpe,
        "cost_sens_pass": _b(report.cost_sens_pass),
        "deflated_sharpe_p": report.deflated_sharpe_p,
        "dsr_pass": _b(report.dsr_pass),
        "book_corr": report.book_corr,
        "book_corr_pass": _b(report.book_corr_pass),
        "profit_factor": report.profit_factor,
        "pf_pass": _b(report.pf_pass),
        "regime_score": report.regime_score,
        "regime_pass": _b(report.regime_pass),
        "stationarity_p": report.stationarity_p,
        "stationarity_pass": _b(report.stationarity_pass),
        "complexity": report.complexity,
        "complexity_pass": _b(report.complexity_pass),
        "annualized_cost_drag": report.annualized_cost_drag,
        "mandatory_passed": report.mandatory_passed,
        "quality_passed": report.quality_passed,
        "tests_passed": report.tests_passed,
        "overall_pass": _b(report.overall_pass),
        "nearest_miss": report.nearest_miss,
        "nearest_margin": report.nearest_margin,
        "classification": report.classification,
        "created_at": report.created_at,
    }
    cols = ", ".join(_RESULT_COLUMNS)
    placeholders = ", ".join(f":{c}" for c in _RESULT_COLUMNS)
    conn.execute(
        f"INSERT OR REPLACE INTO gauntlet_results ({cols}) VALUES ({placeholders})",
        values,
    )
    conn.commit()


def _b(v: bool | None) -> int | None:
    return None if v is None else int(bool(v))


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def run_gauntlet(
    strategy_returns_provider: ReturnsProvider,
    conn: sqlite3.Connection,
    market_data_conn: sqlite3.Connection | None,
    config: GauntletConfig,
) -> GauntletReport:
    """Run the full tiered gauntlet for one strategy and persist the scorecard.

    ``strategy_returns_provider(market_data_conn, cost_multiplier)`` returns a
    BacktestResult net of the full cost model at the given multiplier; it is
    called once at 1x (base run, also feeds the pre-gate daily returns) and
    once at the cost-sensitivity multiplier. ``conn`` is the ledger
    (gauntlet_results / gauntlet_trials / risk_limits); ``market_data_conn``
    is passed through to the provider untouched.

    A pre-gate correlation reject writes a sparse gauntlet_results row
    (book_corr fields + zero aggregates, classification NULL — a routing
    reject, not a performance classification) and logs NO gauntlet_trials
    row, since no statistic was evaluated.

    FOLD SEMANTICS (Phase 1): ``strategy_returns_provider`` is a *declarative*
    rule provider — it runs a single deterministic backtest and returns the
    full net-return series.  The purged walk-forward folds are used to slice
    that pre-computed series into K contiguous OOS segments; the ``train_idx``
    from each fold is structurally computed but NOT passed to the provider and
    has no effect on returns.  Purge/embargo are therefore latent — they
    enforce a clean gap between the last train bar and the first test bar within
    each fold's index arithmetic, but because no per-fold refit occurs, they do
    not change the backtest output.  This becomes load-bearing in Phase 2 when
    fitted strategies (ML, regression-based) will refit on ``train_idx`` inside
    the provider, at which point purge/embargo prevent look-ahead leakage.
    """
    ensure_gauntlet_threshold_rows(conn)
    created_at = datetime.now(timezone.utc).isoformat()

    corr_max = _load_threshold(conn, "correlation_gate")
    max_dd_limit = _load_threshold(conn, "strategy_max_drawdown") / 100.0
    oos_min = _load_threshold(conn, "gauntlet_oos_sharpe_min")
    mc_p_max = _load_threshold(conn, "gauntlet_mc_p_max")
    cost_mult = _load_threshold(conn, "gauntlet_cost_multiplier")
    dsr_p_max = _load_threshold(conn, "gauntlet_dsr_p_max")
    pf_min = _load_threshold(conn, "gauntlet_pf_min")
    regime_min = _load_threshold(conn, "gauntlet_regime_min_frac")
    stat_p_max = _load_threshold(conn, "gauntlet_stationarity_p_max")
    complexity_max = _load_threshold(conn, "gauntlet_complexity_max_nodes")

    # Base backtest (1x costs) — also supplies the pre-gate daily returns.
    base = strategy_returns_provider(market_data_conn, 1.0)
    net = _ensure_datetime_index(base.net_returns)

    # --- Pre-gate: book correlation (hard reject, recorded, no tests) ------
    # An empty/absent book means nothing to correlate against: corr = 0.0.
    book_corr = 0.0
    book_corr_pass = True
    if config.book_returns is not None and len(config.book_returns.columns) > 0:
        daily = net.resample("1D").sum()
        computed = _max_book_corr(daily, config.book_returns)
        if computed is not None:
            book_corr = computed
        if book_corr > corr_max:
            book_corr_pass = False

    if not book_corr_pass:
        report = GauntletReport(
            strategy_id=config.strategy_id, run_id=config.run_id,
            rejected_pre_gate=True,
            book_corr=book_corr, book_corr_pass=False,
            mandatory_passed=0, quality_passed=0, tests_passed=0,
            overall_pass=False,
            nearest_miss="book_corr",
            nearest_margin=corr_max - book_corr,
            classification=None,
            margins={"book_corr": corr_max - book_corr},
            model_cutoff=config.model_cutoff,
            created_at=created_at,
        )
        _write_scorecard(conn, report)
        return report

    margins: dict[str, float] = {"book_corr": corr_max - book_corr}

    # --- Mandatory 1: OOS Sharpe per purged walk-forward fold --------------
    folds = splits_mod.purged_walk_forward_splits(
        net.index, n_folds=config.n_folds, embargo=config.embargo)
    nr = net.to_numpy()
    fold_sharpes = [_annualized_sharpe(nr[test_idx]) for _, test_idx in folds]
    # Per-fold pass rule: every fold must individually exceed the threshold.
    # This is the operative gate — a fold either passes or it does not.
    oos_pass = all(s > oos_min for s in fold_sharpes)

    # D-6 "Profit Mirage" (arXiv 2510.07920) weighting — SCOPE CLARIFICATION:
    # The 2x weight on post-cutoff folds affects ONLY:
    #   (1) the recorded aggregate ``oos_sharpe`` field in the scorecard, and
    #   (2) the garbage-floor check (oos_sharpe < 0.2) in classify(), which
    #       reads the aggregate, not per-fold values.
    # It does NOT affect ``oos_pass`` (per-fold gate above): a fold that fails
    # the individual threshold cannot be rescued by weighting.  The intent is
    # to surface model-cutoff-period performance more prominently in the
    # recorded score, not to change the pass/fail gate logic.
    weights = np.ones(len(folds))
    if config.model_cutoff is not None:
        cutoff_ts = pd.Timestamp(config.model_cutoff)
        if cutoff_ts.tzinfo is None and net.index.tz is not None:
            cutoff_ts = cutoff_ts.tz_localize(net.index.tz)
        for i, (_, test_idx) in enumerate(folds):
            if net.index[test_idx[0]] >= cutoff_ts:
                weights[i] = 2.0
    oos_sharpe = float(np.average(fold_sharpes, weights=weights))
    margins["oos_sharpe"] = min(fold_sharpes) - oos_min

    # --- Mandatory 2: MC permutation ----------------------------------------
    mc_p = mc_mod.permutation_test(
        np.asarray(config.positions, dtype=float),
        np.asarray(config.market_returns, dtype=float),
        n_shuffles=config.n_shuffles, seed=config.seed)
    mc_pass = mc_p < mc_p_max
    margins["monte_carlo"] = mc_p_max - mc_p

    # --- Mandatory 3: max drawdown ------------------------------------------
    max_dd = float(base.max_drawdown)
    dd_pass = max_dd < max_dd_limit
    margins["max_drawdown"] = max_dd_limit - max_dd

    # --- Mandatory 4: cost sensitivity (profitable at 3x modeled costs) -----
    stressed = strategy_returns_provider(market_data_conn, cost_mult)
    cost_sens_sharpe = float(stressed.sharpe)
    cost_sens_pass = cost_sens_sharpe > 0.0
    margins["cost_sensitivity"] = cost_sens_sharpe - 0.0

    # --- Mandatory 5: Deflated Sharpe (run counts itself FIRST) -------------
    conn.execute(
        "INSERT INTO gauntlet_trials "
        "(trial_id, strategy_id, run_id, kind, sharpe, created_at) "
        "VALUES (?, ?, ?, 'gauntlet', ?, ?)",
        (uuid.uuid4().hex, config.strategy_id, config.run_id,
         float(base.sharpe), created_at),
    )
    conn.commit()
    n_trials = dsr_mod.firm_trial_count(conn)
    trial_sharpes = np.array([
        r[0] for r in conn.execute(
            "SELECT sharpe FROM gauntlet_trials WHERE sharpe IS NOT NULL")
    ], dtype=float)
    # trials store annualized Sharpes; DSR works per-period
    trial_sr_pp = trial_sharpes / math.sqrt(HOURS_PER_YEAR)
    var_trials = float(np.var(trial_sr_pp, ddof=1)) if len(trial_sr_pp) >= 2 else 0.0
    sr_pp = float(nr.mean() / nr.std(ddof=1)) if nr.std(ddof=1) > 0 else 0.0
    dsr_prob = dsr_mod.deflated_sharpe_ratio(
        sr_pp, n_trials=n_trials, var_trials=var_trials, n_obs=len(nr),
        skew=float(sstats.skew(nr)),
        kurt=float(sstats.kurtosis(nr, fisher=False)))
    dsr_p = 1.0 - dsr_prob
    dsr_pass = dsr_p < dsr_p_max
    margins["deflated_sharpe"] = dsr_p_max - dsr_p

    # --- Quality 1: profit factor -------------------------------------------
    pf = profit_factor(net)
    pf_pass = pf > pf_min
    margins["profit_factor"] = pf - pf_min

    # --- Quality 2: vol-tercile regime robustness ---------------------------
    market = _ensure_datetime_index(config.market_returns)
    regime_score = vol_tercile_regime_score(net, market, window=config.vol_window)
    regime_pass = regime_score >= regime_min - 1e-12
    margins["regime"] = regime_score - regime_min

    # --- Quality 3: signal stationarity (ADF + KPSS agreement) --------------
    stat_p, _kpss_p, stat_pass, stat_margin = stationarity_agreement(
        np.asarray(config.signal, dtype=float), p_max=stat_p_max)
    margins["stationarity"] = stat_margin

    # --- Bonus: AST complexity flag ------------------------------------------
    complexity: int | None = None
    complexity_pass: bool | None = None
    if config.strategy_source is not None:
        complexity = ast_complexity(config.strategy_source)
        complexity_pass = complexity < complexity_max

    # --- Aggregate -----------------------------------------------------------
    mandatory = {
        "oos_sharpe": oos_pass,
        "monte_carlo": mc_pass,
        "max_drawdown": dd_pass,
        "cost_sensitivity": cost_sens_pass,
        "deflated_sharpe": dsr_pass,
    }
    quality = {
        "profit_factor": pf_pass,
        "regime": regime_pass,
        "stationarity": stat_pass,
    }
    mandatory_passed = sum(mandatory.values())
    quality_passed = sum(quality.values())
    tests_passed = mandatory_passed + quality_passed + (1 if complexity_pass else 0)
    overall_pass = (
        mandatory_passed == MANDATORY_TOTAL and quality_passed >= QUALITY_REQUIRED
    )

    failing = {
        name: margins[name]
        for name, passed in {**mandatory, **quality}.items()
        if not passed
    }
    if failing:
        nearest_miss = max(failing, key=failing.get)
        nearest_margin = failing[nearest_miss]
    else:
        nearest_miss, nearest_margin = None, None

    classification = classify(
        mandatory_passed, quality_passed, oos_sharpe,
        [margins[n] for n, p in mandatory.items() if not p])

    report = GauntletReport(
        strategy_id=config.strategy_id, run_id=config.run_id,
        rejected_pre_gate=False,
        book_corr=book_corr, book_corr_pass=True,
        oos_sharpe=oos_sharpe, oos_sharpe_pass=oos_pass,
        oos_sharpe_margin=margins["oos_sharpe"],
        fold_sharpes=fold_sharpes,
        monte_carlo_p=mc_p, monte_carlo_pass=mc_pass,
        max_drawdown=max_dd, max_dd_pass=dd_pass,
        cost_sens_sharpe=cost_sens_sharpe, cost_sens_pass=cost_sens_pass,
        deflated_sharpe_p=dsr_p, dsr_pass=dsr_pass,
        profit_factor=pf, pf_pass=pf_pass,
        regime_score=regime_score, regime_pass=regime_pass,
        stationarity_p=stat_p, stationarity_pass=stat_pass,
        complexity=complexity, complexity_pass=complexity_pass,
        annualized_cost_drag=float(base.annualized_cost_drag),
        mandatory_passed=mandatory_passed, quality_passed=quality_passed,
        tests_passed=tests_passed, overall_pass=overall_pass,
        nearest_miss=nearest_miss, nearest_margin=nearest_margin,
        classification=classification, margins=margins,
        model_cutoff=config.model_cutoff, created_at=created_at,
    )
    _write_scorecard(conn, report)
    return report
