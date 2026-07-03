# codemap: datax/
generated from 4e3040d by scripts/codemap.py — regen after merges; if HEAD has moved far past this hash, regenerate before trusting.

## datax/__init__.py
> datax — Hyperliquid market-data backfill package (P0.8).

## datax/backfill.py
> datax.backfill — Hyperliquid market-data backfill runner.
imports: datax, datax.store
- `def run_backfill(conn, *, coins, do_candles=True, do_funding=True, candle_start_ms=None, candle_end_ms=None, funding_start_ms=None, funding_end_ms=None) -> None` — Core backfill logic.  Called by __main__ and directly by tests.
- `def _parse_args() -> argparse.Namespace`
- `def main() -> None`

## datax/catalog.py
> datax.catalog — data_catalog + listings (PIT) tables.
- `def ensure_schema(conn) -> None` — Create data_catalog + listings if absent. Idempotent.
- `def register_dataset(conn, *, dataset_id, name, description, source, asset_class, frequency, start_date, end_date, update_schedule, duckdb_table, schema, row_count, quality_score=None, quality_notes=None, pit_verified=False, last_qa_at=None, status='active') -> None` — Upsert a data_catalog row by dataset_id. Re-registering the same
- `def register_listing(conn, *, market, venue, listed_at, delisted_at=None) -> None` — Insert a PIT listings row. Re-adding the same (market, venue,

## datax/data_agent.py
> datax.data_agent — the Data Agent LLM role (P3-DAG-1 / E14).
imports: orchestrator, orchestrator.ledger
- `def build_data_agent_prompt(request) -> str` — Render the structured task text the Data Agent receives (design lines
- `def _static_check(script_content) -> str | None` — Static validation only — the script is NEVER executed or imported
- `def _reply(text) -> dict`
- `async def register_etl_script_tool(args) -> dict[str, Any]`
- `async def mark_request_unfulfillable_tool(args) -> dict[str, Any]`
- `def build_data_agent_mcp_server()` — In-process SDK MCP server for the Data Agent session. Tools surface as
- `def fulfill_data_request(request_id, *, max_turns=20, max_budget_usd=3.0, timeout_s=1200) -> dict` — Run one Data Agent session for one pending request (design §1: one

## datax/etl_runner.py
> datax.etl_runner — deterministic ETL runner gated by Data QA (P3-DAG-2 / E15).
imports: datax, datax.qa, orchestrator, orchestrator.ledger, research.sandbox, scripts
- `def _now_iso() -> str`
- `def _load_rows_into_store(dataset_name, required_columns, rows) -> None` — Create (if absent) and upsert the dataset table in the time-series
- `def _fail(conn, request_id, reason) -> dict`
- `def run_etl_request(request_id, *, allowed_hosts=None, timeout=300.0) -> dict` — Execute one registered ETL script deterministically and gate the
- `def due_for_refresh(conn, now_ms=None) -> list[str]` — request_ids of 'available' Data-Agent datasets whose catalog

## datax/hl_api.py
> datax.hl_api — thin Hyperliquid /info client.
- `def info(payload) -> Any` — POST payload to HL /info, return parsed JSON.
- `def top_perps(n=50) -> list[str]` — Return the top-N perp coins by 24h notional volume, excluding delisted.
- `def candle_snapshot(coin, interval, start_ms, end_ms) -> list[dict]` — Fetch all candles for coin/interval in [start_ms, end_ms).
- `def funding_history(coin, start_ms, end_ms) -> list[dict]` — Fetch funding history for coin in [start_ms, end_ms).

## datax/qa.py
> datax.qa — deterministic sanity checks after backfill.
imports: datax.store
- `def _is_hard_failure(result) -> bool`
- `def _check_candles(conn, coin, interval) -> dict` — Run all candle checks for one (coin, interval) pair.
- `def _to_ms(value) -> int | None` — Normalize a datetime cell to UTC epoch-ms: int/float ms, or ISO-8601.
- `def qa_dataset(rows, *, required_columns, frequency, now_ms=None) -> dict` — Deterministic QA gate for a Data-Agent ETL result, run BEFORE any
- `def run_qa(conn, coins=None, intervals=None) -> dict` — Run all QA checks. Returns report dict.
- `def _parse_args() -> argparse.Namespace`
- `def main() -> None`

## datax/requests.py
> datax.requests — the Data Team request pipeline (P3-DAG-1 / E14).
- `def _now() -> str`
- `def _gen_id() -> str`
- `def _row_to_dict(row, cursor) -> dict`
- `def submit_data_request(conn, *, dataset_name, description, required_columns, frequency, market, min_start_date, requested_by=None, strategy_id=None, ideal_start_date=None, source_hint=None, source_docs_url=None, alternative_sources=None, priority=1) -> dict` — File (or dedupe) a data request. Returns one of:
- `def get_request(conn, request_id) -> dict | None` — Fetch one data_requests row as a dict, or None.
- `def next_pending_request(conn) -> dict | None` — Highest-priority (then oldest) pending request, or None.

## datax/reservoir_backfill.py
> Backfill 1h candles older than the HL API window from Hydromancer Reservoir.
imports: datax
- `def resample_1s_to_1h(df) -> list[dict]` — 1s rows -> 1h OHLCV rows (dicts matching the candles table).
- `def fetch_day(day, tmpdir) -> Path | None` — Download one day's parquet via aws CLI (requester-pays). None if absent.
- `def backfill_range(start, end, coins, db_path=None) -> dict` — Inclusive date range. Returns {date_iso: rows_upserted} (-1 = missing).
- `def main() -> int`

## datax/store.py
> datax.store — SQLite connection factory and schema for market_data.db.
- `def connect(path=MARKET_DATA_PATH) -> sqlite3.Connection` — Open a market_data connection with standard pragmas.
- `def init_schema(conn) -> None` — Create tables if they don't exist (idempotent).
- `def upsert_candles(conn, candles) -> int` — Insert or replace candle rows. Returns number of rows affected.
- `def upsert_funding(conn, rows) -> int` — Insert or replace funding rows. Returns number of rows affected.
- `def log_backfill(conn, *, source, coin, kind, from_ts, to_ts, rows) -> None` — Append a row to backfill_log.
