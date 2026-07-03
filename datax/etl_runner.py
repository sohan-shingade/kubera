"""datax.etl_runner — deterministic ETL runner gated by Data QA (P3-DAG-2 / E15).

The Data Agent WRITES scripts (#15); THIS runner executes them — never the
LLM (design §1 line ~806, closes the fabricated-data gap). Execution happens
inside the E12 sandbox (`research.sandbox.run_in_sandbox` mode="data_agent"):
empty env (no secrets, structurally), scratch-only writes, and network ONLY
through the in-runner `fetch_url(url)` chokepoint gated by the
`allowed_hosts` whitelist — never flint providers or raw sockets (the runner
re-checks the script statically before every run and rejects those imports
with a clear error, even if the file was edited after registration).

Flow per request (status 'qa' -> 'available' | 'failed'):
  1. refuse anything unregistered (no row / wrong status / missing file)
  2. static re-check (datax.data_agent._static_check — one denylist, reused)
  3. sandbox-execute: script's `etl(params) -> list[dict]`
  4. Data QA gate (datax.qa.qa_dataset) BEFORE any catalog write
  5. fail -> data_requests 'failed' + reason + alert
     pass -> rows loaded into the time-series store (market_data.db table
     named dataset_name), data_catalog row registered with its
     update_schedule, request 'available', and the generated researcher
     prompt inventory block regenerated (same hook `kub market add` uses) so
     the NEXT research cycle sees the dataset.
"""
from __future__ import annotations

import json
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from research.sandbox import run_in_sandbox

# Curated egress whitelist for ETL scripts (design §1/§2b: "egress
# whitelisted to data hosts only"). Extend only after deliberate review.
ALLOWED_DATA_HOSTS = (
    "api.hyperliquid.xyz",
    "api.alternative.me",  # Fear & Greed index (§1 Sentiment)
)

# update_schedule registered on the catalog row, derived from the dataset's
# frequency (design examples: "daily_0200_utc" | "manual").
_SCHEDULE_BY_FREQ = {"1h": "hourly", "8h": "every_8h", "1d": "daily",
                     "tick": "manual"}
_SCHEDULE_INTERVAL_MS = {"hourly": 3_600_000, "every_8h": 8 * 3_600_000,
                         "daily": 24 * 3_600_000}

_SQL_TYPE = {"datetime": "INTEGER", "float": "REAL", "integer": "INTEGER",
             "string": "TEXT", "boolean": "INTEGER"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_rows_into_store(dataset_name: str, required_columns: list[dict],
                          rows: list[dict]) -> None:
    """Create (if absent) and upsert the dataset table in the time-series
    store. datetime cells are normalized to UTC epoch-ms INTEGERs; the first
    declared datetime column is the primary key (QA has already proven it
    unique and monotonic). Idempotent: INSERT OR REPLACE."""
    from datax import store  # module attr resolved at call time (def-time
    from datax.qa import _to_ms  # binding gotcha — see 2026-06-05 incident)

    names = [c["name"] for c in required_columns]
    ts_col = next((c["name"] for c in required_columns
                   if c.get("type") == "datetime"), None)
    col_defs = ", ".join(
        f"{c['name']} {_SQL_TYPE.get(c.get('type', 'string'), 'TEXT')}"
        for c in required_columns)
    pk = f", PRIMARY KEY ({ts_col})" if ts_col else ""

    conn = store.connect(store.MARKET_DATA_PATH)
    try:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {dataset_name} ({col_defs}{pk})")
        placeholders = ", ".join("?" for _ in names)
        datetime_cols = {c["name"] for c in required_columns
                         if c.get("type") == "datetime"}
        conn.executemany(
            f"INSERT OR REPLACE INTO {dataset_name} "
            f"({', '.join(names)}) VALUES ({placeholders})",
            [tuple(_to_ms(r[n]) if n in datetime_cols else r[n]
                   for n in names) for r in rows])
        conn.commit()
    finally:
        conn.close()


def _fail(conn: sqlite3.Connection, request_id: str, reason: str) -> dict:
    from orchestrator import alerts

    conn.execute(
        "UPDATE data_requests SET status='failed', failure_reason=? "
        "WHERE request_id=?", (reason, request_id))
    conn.commit()
    alerts.alert("warning", f"data request {request_id} failed", reason)
    return {"request_id": request_id, "status": "failed",
            "failure_reason": reason}


def run_etl_request(
    request_id: str,
    *,
    allowed_hosts: list[str] | None = None,
    timeout: float = 300.0,
) -> dict:
    """Execute one registered ETL script deterministically and gate the
    result through Data QA. Returns {"request_id", "status", ...}; raises
    ValueError when refusing an unregistered/unknown request (nothing to
    mark failed — that is a caller error, not a data failure)."""
    from datax import data_agent
    from datax.qa import qa_dataset
    from orchestrator.ledger import ledger

    with ledger() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM data_requests WHERE request_id=?",
            (request_id,)).fetchone()
        if row is None:
            raise ValueError(f"unknown data request {request_id!r}")
        if row["status"] != "qa" or not row["script_path"]:
            raise ValueError(
                f"request {request_id} has no registered script "
                f"(status={row['status']!r}) — the runner only executes "
                "scripts registered via the Data Agent")
        request = dict(row)

    script_file = Path(data_agent.SCRIPTS_DIR) / Path(
        request["script_path"]).name
    if not script_file.exists():
        raise ValueError(
            f"registered script {request['script_path']} does not exist "
            f"at {script_file}")
    script = script_file.read_text()

    with ledger() as conn:
        conn.row_factory = sqlite3.Row

        # Static re-check at run time (file may have changed since
        # registration): flint providers / raw network imports never execute.
        reason = data_agent._static_check(script)
        if reason:
            return _fail(conn, request_id,
                         f"static check rejected the registered script: "
                         f"{reason}")

        required_columns = json.loads(request["required_columns"])
        params = {
            "dataset_name": request["dataset_name"],
            "market": request["market"],
            "frequency": request["frequency"],
            "min_start_date": request["min_start_date"],
        }
        hosts = list(allowed_hosts if allowed_hosts is not None
                     else ALLOWED_DATA_HOSTS)
        with tempfile.TemporaryDirectory(prefix="etl_sandbox_") as scratch:
            try:
                result = run_in_sandbox(
                    script, params, scratch,
                    mode="data_agent", allowed_hosts=hosts, timeout=timeout)
            except Exception as exc:  # noqa: BLE001 — sandbox hard failure
                return _fail(conn, request_id,
                             f"sandbox execution failed: "
                             f"{type(exc).__name__}: {exc}")
        if "error" in result:
            return _fail(conn, request_id,
                         f"script error: {result['error']}")

        rows = result.get("rows", [])
        report = qa_dataset(rows, required_columns=required_columns,
                            frequency=request["frequency"])
        if not report["passed"]:
            return _fail(conn, request_id,
                         "Data QA failed: " + "; ".join(report["failures"]))

        # QA passed — load store, register catalog, flip to available.
        dataset_name = request["dataset_name"]
        _load_rows_into_store(dataset_name, required_columns, rows)

        from datax import catalog
        catalog.ensure_schema(conn)
        update_schedule = _SCHEDULE_BY_FREQ.get(
            request["frequency"], "manual")
        catalog.register_dataset(
            conn,
            dataset_id=dataset_name,
            name=dataset_name,
            description=request["description"],
            source=request["source_hint"] or "data_agent",
            asset_class="crypto_perp",
            frequency=request["frequency"],
            start_date=report["start_date"],
            end_date=report["end_date"],
            update_schedule=update_schedule,
            duckdb_table=dataset_name,
            schema=request["required_columns"],
            row_count=report["row_count"],
            quality_score=report["quality_score"],
            quality_notes="; ".join(report["flags"]) or None,
            pit_verified=True,
            last_qa_at=_now_iso(),
            status="active",
        )
        conn.execute(
            "UPDATE data_requests SET status='available', fulfilled_at=?, "
            "quality_score=? WHERE request_id=?",
            (_now_iso(), report["quality_score"], request_id))
        conn.commit()

    # Regenerate the researcher prompt's generated inventory block (same
    # hook kub market add uses) so the NEXT cycle sees the dataset.
    from datax import store
    from scripts import gen_data_inventory
    md_conn = store.connect(store.MARKET_DATA_PATH)
    try:
        store.init_schema(md_conn)  # idempotent — fresh DBs lack candles/funding
        gen_data_inventory.regenerate(md_conn)
    finally:
        md_conn.close()

    return {"request_id": request_id, "status": "available",
            "dataset_id": request["dataset_name"],
            "row_count": report["row_count"],
            "quality_score": report["quality_score"],
            "flags": report["flags"]}


def due_for_refresh(conn: sqlite3.Connection,
                    now_ms: int | None = None) -> list[str]:
    """request_ids of 'available' Data-Agent datasets whose catalog
    last_qa_at is older than their registered update_schedule interval —
    the scheduler re-runs these through run_etl_request (after resetting
    status to 'qa'). 'manual' schedules are never due."""
    now = now_ms if now_ms is not None else int(
        datetime.now(timezone.utc).timestamp() * 1000)
    due: list[str] = []
    try:
        cat_rows = conn.execute(
            "SELECT duckdb_table, update_schedule, last_qa_at "
            "FROM data_catalog WHERE status='active'").fetchall()
    except sqlite3.OperationalError:  # no catalog yet
        return []
    for duckdb_table, schedule, last_qa_at in cat_rows:
        interval = _SCHEDULE_INTERVAL_MS.get(schedule)
        if interval is None or not last_qa_at:
            continue
        qa_ms = int(datetime.fromisoformat(last_qa_at).timestamp() * 1000)
        if now - qa_ms <= interval:
            continue
        req = conn.execute(
            "SELECT request_id FROM data_requests WHERE dataset_name=? "
            "AND status='available' ORDER BY fulfilled_at DESC LIMIT 1",
            (duckdb_table,)).fetchone()
        if req:
            due.append(req[0])
    return due
