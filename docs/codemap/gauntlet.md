# codemap: gauntlet/
generated from 5457f66 by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## gauntlet/__init__.py
> Kubera v2 gauntlet — backtest engine + statistical gates (Phase 1).

## gauntlet/costs.py
> gauntlet.costs — fill cost model (KUBERA_V2_DESIGN.md §4, audit B2).
- `def resolve_fee_bps(conn, *, execution_style, venue='hyperliquid', tier='base', as_of=None) -> float` — Fee in bps from the fee_schedule table for a declared execution style.
- `def per_coin_cost_bps(coins, *, fee_bps, half_spread_bps=0.0, impact_bps=0.0) -> pd.Series` — Total cost per fill in bps of traded notional, per coin.

## gauntlet/dsr.py
> gauntlet.dsr — Probabilistic and Deflated Sharpe Ratio (Phase 1 E3).
- `def probabilistic_sharpe_ratio(sharpe, sharpe_benchmark, n_obs, skew=0.0, kurt=3.0) -> float` — P[true SR > sharpe_benchmark | observed sharpe], non-normality adjusted.
- `def expected_max_sharpe(n_trials, var_trials) -> float` — E[max SR] over ``n_trials`` independent trials with SR variance ``var_trials``.
- `def deflated_sharpe_ratio(sharpe, *, n_trials, var_trials, n_obs, skew=0.0, kurt=3.0) -> float` — PSR deflated by the expected max Sharpe across ``n_trials`` trials.
- `def firm_trial_count(conn) -> int` — Firm-wide cumulative trial count N from the gauntlet_trials table.

## gauntlet/engine.py
> gauntlet.engine — vectorized hourly backtest engine (KUBERA_V2_DESIGN.md §4).
imports: gauntlet
- `class BacktestResult()` — Outputs of one backtest run.  Series are indexed by held-hour bar.
- `def run_backtest(positions, closes, funding=None, *, fee_bps, half_spread_bps=0.0, impact_bps=0.0, cost_multiplier=1.0) -> BacktestResult` — Vectorized hourly backtest. See module docstring for conventions.
- `def load_closes(conn, coins, interval='1h', start=None, end=None) -> pd.DataFrame` — Wide close-price frame from the candles table.
- `def load_funding(conn, coins, start=None, end=None) -> pd.DataFrame` — Wide hourly funding-rate frame from the funding table.

## gauntlet/gates.py
> gauntlet.gates — tiered gauntlet gates + scorecard (Phase 1 E5).
imports: gauntlet, gauntlet.engine
- `class GauntletConfig()` — Inputs for one gauntlet run (everything the provider doesn't supply).
- `class GauntletReport()` — Full scorecard for one run — mirrors the gauntlet_results row plus
- `def ensure_gauntlet_threshold_rows(conn) -> None` — Seed the gauntlet-owned risk_limits rows (idempotent).
- `def _load_threshold(conn, limit_id) -> float`
- `def profit_factor(net) -> float` — Gross wins / gross losses on the net return series (inf if no losses).
- `def vol_tercile_regime_score(net, market_returns, window=24) -> float` — Fraction of realized-vol-percentile terciles in which the strategy is
- `def stationarity_agreement(signal, p_max=0.05) -> tuple[float, float, bool, float]` — ADF (autolag BIC) + KPSS agreement on the signal series (§4 test #8).
- `def ast_complexity(source) -> int` — AST node count of the strategy source (§4 test #9, bonus flag).
- `def classify(mandatory_passed, quality_passed, oos_sharpe, failing_mandatory_margins) -> str` — CANONICAL classification (§3b Fix 5 table).
- `def _ensure_datetime_index(series) -> pd.Series` — Engine series may be indexed by epoch-ms ints (market_data grid);
- `def _annualized_sharpe(arr) -> float`
- `def _max_book_corr(daily, book_returns) -> float | None` — Max pairwise Pearson corr of the candidate's daily returns vs each
- `def _write_scorecard(conn, report) -> None`
- `def _b(v) -> int | None`
- `def run_gauntlet(strategy_returns_provider, conn, market_data_conn, config) -> GauntletReport` — Run the full tiered gauntlet for one strategy and persist the scorecard.

## gauntlet/mc.py
> gauntlet.mc — Monte Carlo significance tests (Phase 1 E4).
- `def _sharpe(returns) -> float` — Per-period Sharpe (mean/std, ddof=1); 0.0 for degenerate series.
- `def permutation_test(positions, asset_returns, n_shuffles=1000, seed=0) -> float` — Permutation-test p-value for the strategy Sharpe.
- `def block_bootstrap_sharpe_ci(returns, n_reps=1000, block_size=DEFAULT_BLOCK_SIZE, confidence=0.95, seed=0) -> tuple[float, float, float]` — Stationary block bootstrap CI for the per-period Sharpe ratio.

## gauntlet/splits.py
> gauntlet.splits — purged walk-forward splitter (Phase 1 E2).
- `def purged_walk_forward_splits(index, n_folds=3, embargo=DEFAULT_EMBARGO) -> list[tuple[np.ndarray, np.ndarray]]` — Return ``n_folds`` (train_idx, test_idx) positional-index pairs.
