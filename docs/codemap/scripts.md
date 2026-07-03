# codemap: scripts/
generated from 5457f66 by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## scripts/backfill_paper_fills_after_lock_fix.py
> One-off backfill: re-ingest paper-trading fills from Flint after the
imports: orchestrator, orchestrator.ledger
- `def _now_iso() -> str`
- `def _calendar_days_since(stage_entered_at) -> int`
- `def main() -> None`

## scripts/backfill_paper_sessions.py
> One-off: any strategy whose stage is paper_trading (or above) but
imports: orchestrator, orchestrator.ledger
- `def main() -> None`

## scripts/backfill_walk_forward.py
> One-off backfill: re-run every strategy at stage='backtested' on the
imports: orchestrator, orchestrator.ledger
- `def main() -> None`

## scripts/calibrate_v1.py
> Retroactive v1 calibration — run every recovered v1 strategy through the
imports: gauntlet, orchestrator
- `class Reconstruction()` — Reconstructed inputs for one strategy's gauntlet run.
- `def weekday_hour_utc(index) -> tuple[np.ndarray, np.ndarray]` — (weekday Mon=0, hour-of-day) arrays for a t_open epoch-ms index.
- `def expand_hold(triggers, hold_bars, reentry_gap=1) -> pd.Series` — Expand signed entry triggers into mutually-exclusive held weights.
- `def _logret(close, lag) -> pd.Series`
- `def build_gen_bar_thrust(ohlc) -> Reconstruction` — GenBarThrust(u=3,z=2.5,hold=6): TR-z > 2.5 + close-position thrust,
- `def build_eth_lowvol_breakout(ohlc) -> Reconstruction` — EthLowVolBreakoutCont(rv=720,rl=4320,p=0.3,w=48,s=1.5,h=12):
- `def build_weekly_reversal(ohlc) -> Reconstruction` — WeeklyReversal(168h,Mon00UTC): fade the trailing-week return, 0.95
- `def build_liquidation_flush(ohlc) -> Reconstruction` — LiquidationFlushReversal_thr-0.025_H18: long SOL on deep intrabar
- `def build_weekend_long_sol(ohlc) -> Reconstruction` — WeekendLongSolMom(trail=168h,thr=0.00,cf=1.00): long SOL Fri 22 UTC ->
- `def build_sol_flush_reversion(ohlc) -> Reconstruction` — SolFlushReversion(lb=48h,thr=-0.10,hold=72h,cf=1.00).
- `def build_btc_midweek_bid(ohlc) -> Reconstruction` — BtcMidWeekBid(W00UTC+24h): long BTC Wed 00 UTC, 24h hold, full size.
- `def build_sol_btc_regime(ohlc) -> Reconstruction` — SolBtcRegimeLong(tw168h,zlb168,zt0.50): daily-rebalanced long-only SOL
- `def build_btc_monday_weekstart(ohlc) -> Reconstruction` — BtcMondayWeekstartLong(Mon00UTC,H72h): long BTC Mon 00 UTC, 72h hold,
- `def build_sol_six_hour_thrust(ohlc) -> Reconstruction` — SolSixHourThrustReversion(lb6h,hold12h,p85): fade 6h-return percentile
- `def family_for_name(name) -> str | None` — Map a v1 strategy_name to its reconstructor family (None = unknown).
- `def md5_of(path) -> str`
- `def table_row_counts(conn) -> dict[str, int]`
- `def load_ohlc(md_conn, coins) -> dict[str, pd.DataFrame]`
- `def load_funding_hourly(md_conn, coins) -> pd.DataFrame` — Hourly funding rates floored onto the candle hour grid (raw rows carry
- `def _check_no_existing_run(conn, run_id) -> None` — Refuse if gauntlet_results already has any rows for run_id.
- `def run_calibration(ledger_path, market_path, report_path, run_id) -> dict`
- `def write_report(path, rows, run_id, fee_bps, md5_before, md5_after, grew, applied) -> None`
- `def main() -> int`

## scripts/codemap.py
> Generate per-package codemap shards for agent code lookups.
- `def _sig(node) -> str`
- `def _doc1(node) -> str`
- `def _imports(tree) -> list[str]`
- `def _module_lines(path) -> list[str]`
- `def main() -> None`

## scripts/download_funding_hyperliquid.py
> Download historical funding rates from Hyperliquid into kubera/data/flint.duckdb.
- `def _download_one(provider, store, market, start_ts, end_ts) -> int`
- `def main() -> None`

## scripts/download_funding_multi_venue.py
> Download historical funding rates from multiple CEX venues into the
- `def _provider_for(venue)` — Return a Flint funding provider instance for the given venue.
- `def _download_one(venue, market, start_ts, end_ts, store) -> int` — Fetch funding for (venue, market) and upsert. Returns rows written.
- `def main() -> None`

## scripts/download_sol_perp_pyth.py
> Download PERP candles from Pyth Benchmarks into kubera/data/flint.duckdb.
- `def _chunk_ranges(start_ts, end_ts, chunk_s)`
- `def _download_resolution(provider, store, market, resolution_s, label, start_ts, end_ts) -> int`
- `def main() -> None`

## scripts/gen_data_inventory.py
> Regenerates the HL-native market-data inventory block in
imports: datax, orchestrator.ledger
- `def _iso_date(ms) -> str`
- `def render(md_conn) -> str` — Render the HL-native backtest-fill data table from market_data.db.
- `def _render_data_agent_datasets() -> list[str]` — Data-Agent-fulfilled datasets from the ledger's data_catalog
- `def regenerate(md_conn, prompt_path=None) -> None` — Insert-or-replace the generated block in prompt_path.
- `def main() -> None`

## scripts/progress.py
> Kubera build progress — generated, never hand-typed.
- `class Phase()`
- `def exit_progress(doc) -> tuple[int, int]` — (checked, total) exit-criteria boxes in docs/<doc>. (0,0) if absent.
- `def commit_count(tag_re) -> int` — Commits whose subject matches the phase tag. 0 if not a git repo.
- `def test_count() -> int | None` — Collected test count via pytest. None if pytest unavailable/errors.
- `def status_for(checked, total, commits) -> str`
- `def render(tests) -> str`
- `def intent_header() -> str` — Hand-written intent block (phase goals), preserved above the generated block.
- `def build_document(tests) -> str`
- `def main() -> int`

## scripts/recover_from_flint.py
> Recover Kubera ledger by reading Flint's paper_sessions as source of truth.
imports: orchestrator.ledger
- `def _now_iso() -> str`
- `def _ts_to_iso(epoch) -> str`
- `def _extract_parent_signal_id(strategy_code) -> str | None` — Strategies generated by kubera/orchestrator/flint_bridge embed a
- `def _flint_to_kubera_stage(flint_status) -> str`
- `def _ensure_ledger()` — Make sure the ledger has the schema (handles wiped / fresh ledgers).
- `def _seed_agents(conn) -> int`
- `def _seed_signal(conn, signal_id, market) -> bool` — Idempotent insert of a signal row. Returns True if inserted, False if skipped.
- `def _seed_strategy(conn, strategy_id, parent_signal_id, strategy_name, venue_paper_id, flint_status, started_at, stopped_at) -> bool` — Idempotent strategy row + transitions.
- `def _read_sessions_via_http(base_url) -> tuple[list[tuple], list[str]]` — Fall back path when Flint's DuckDB is locked (flint serve is up).
- `def main() -> None`

## scripts/verify_billing.py
> P0.1 billing verification (KUBERA_V2_DESIGN.md §0b, pre-launch checklist item 1).
- `def main() -> int`
