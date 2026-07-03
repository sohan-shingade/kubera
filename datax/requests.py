"""datax.requests — the Data Team request pipeline (P3-DAG-1 / E14).

Per KUBERA_V2_DESIGN.md §1 ("Data Request Flow" / "Priority and
Deduplication"), researchers never wait for data: they file a `data_requests`
row and move on; the Data Agent fulfills asynchronously and the dataset shows
up in the catalog for the NEXT research cycle.

Dedup contract (design lines 640, 818-846):
  - already in the data_catalog covering the requested range
      -> {"status": "already_available"} — nothing enqueued (the
         (source, symbol, date_range) cache key: same dataset name/table,
         same frequency, catalog start_date covers min_start_date).
  - an equivalent request is in flight (same dataset_name/market/frequency,
    status pending|building|qa) -> NO new row; priority bumped to
    MAX(existing, new) and the requesting strategy appended to
    blocked_strategies -> {"status": "already_in_progress"}.
  - a previously FAILED request never blocks resubmission.

The `data_requests` table is created by migration 13 (orchestrator/migrations)
and mirrored in ledger.SCHEMA; this module only reads/writes it.
"""
from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone

VALID_FREQUENCIES = ("1h", "1d", "8h", "tick")

# dataset_name becomes a DuckDB table name and the ETL script filename —
# identifier-safe only.
_DATASET_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")

_IN_FLIGHT_STATUSES = ("pending", "building", "qa")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _gen_id() -> str:
    return f"req_{uuid.uuid4().hex[:12]}"


def _row_to_dict(row: sqlite3.Row | tuple, cursor) -> dict:
    cols = [c[0] for c in cursor.description]
    return dict(zip(cols, row))


def submit_data_request(
    conn: sqlite3.Connection,
    *,
    dataset_name: str,
    description: str,
    required_columns: list[dict],
    frequency: str,
    market: str,
    min_start_date: str,
    requested_by: str | None = None,
    strategy_id: str | None = None,
    ideal_start_date: str | None = None,
    source_hint: str | None = None,
    source_docs_url: str | None = None,
    alternative_sources: list | None = None,
    priority: int = 1,
) -> dict:
    """File (or dedupe) a data request. Returns one of:

      {"status": "already_available", "dataset_id": ...}
      {"status": "already_in_progress", "request_id": ..., "priority": ...}
      {"status": "pending", "request_id": ..., "queue_position": N}

    Raises ValueError on an under-specified request (vague requests produce
    wrong datasets — design §1).
    """
    if not _DATASET_NAME_RE.match(dataset_name or ""):
        raise ValueError(
            f"dataset_name {dataset_name!r} must be identifier-safe "
            "([A-Za-z][A-Za-z0-9_]*) — it becomes a DuckDB table and script "
            "filename")
    if frequency not in VALID_FREQUENCIES:
        raise ValueError(
            f"frequency {frequency!r} must be one of {VALID_FREQUENCIES}")
    if not description:
        raise ValueError("description is required")
    if not market:
        raise ValueError("market is required")
    if not min_start_date:
        raise ValueError("min_start_date is required")
    if not required_columns or not isinstance(required_columns, list):
        raise ValueError("required_columns must be a non-empty list of "
                         "{'name', 'type', 'description'} specs")
    for col in required_columns:
        if not isinstance(col, dict) or not col.get("name") or not col.get("type"):
            raise ValueError(
                f"required_columns entry {col!r} must have 'name' and 'type'")
    priority = int(priority)
    if not 1 <= priority <= 5:
        raise ValueError("priority must be 1..5")

    # 1) Catalog cache key (design line 640): skip if it exists in the catalog.
    #    data_catalog is created lazily by datax.catalog; tolerate its absence.
    try:
        cur = conn.execute(
            """
            SELECT dataset_id FROM data_catalog
            WHERE (name = ? OR duckdb_table = ?)
              AND frequency = ?
              AND status = 'active'
              AND (start_date IS NULL OR start_date <= ?)
            """,
            (dataset_name, dataset_name, frequency, min_start_date),
        )
        hit = cur.fetchone()
    except sqlite3.OperationalError:  # no data_catalog table yet
        hit = None
    if hit:
        return {"status": "already_available", "dataset_id": hit[0]}

    # 2) In-flight dedup (design lines 822-846): bump priority + append the
    #    blocked strategy; never re-enqueue.
    cur = conn.execute(
        """
        SELECT request_id, priority FROM data_requests
        WHERE dataset_name = ? AND market = ? AND frequency = ?
          AND status IN (?, ?, ?)
        """,
        (dataset_name, market, frequency, *_IN_FLIGHT_STATUSES),
    )
    existing = cur.fetchone()
    if existing:
        request_id, old_priority = existing[0], int(existing[1] or 1)
        new_priority = max(old_priority, priority)
        if strategy_id:
            conn.execute(
                """
                UPDATE data_requests
                SET priority = ?,
                    blocked_strategies = json_insert(
                        COALESCE(blocked_strategies, '[]'), '$[#]', ?)
                WHERE request_id = ?
                """,
                (new_priority, strategy_id, request_id),
            )
        else:
            conn.execute(
                "UPDATE data_requests SET priority = ? WHERE request_id = ?",
                (new_priority, request_id),
            )
        return {"status": "already_in_progress", "request_id": request_id,
                "priority": new_priority}

    # 3) New request.
    request_id = _gen_id()
    created_at = _now()
    blocked = json.dumps([strategy_id] if strategy_id else [])
    conn.execute(
        """
        INSERT INTO data_requests (
            request_id, requested_by, status, dataset_name, description,
            required_columns, frequency, market, min_start_date,
            ideal_start_date, source_hint, source_docs_url,
            alternative_sources, priority, blocked_strategies, created_at
        ) VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            request_id, requested_by, dataset_name, description,
            json.dumps(required_columns), frequency, market, min_start_date,
            ideal_start_date, source_hint, source_docs_url,
            json.dumps(alternative_sources) if alternative_sources else None,
            priority, blocked, created_at,
        ),
    )
    # Queue position is computable (no fabricated ETAs — design line 764):
    # pending rows that outrank this one (higher priority, or same priority
    # filed earlier).
    pos = conn.execute(
        """
        SELECT COUNT(*) FROM data_requests
        WHERE status = 'pending'
          AND (priority > ? OR (priority = ? AND created_at <= ?))
        """,
        (priority, priority, created_at),
    ).fetchone()[0]
    return {"status": "pending", "request_id": request_id,
            "queue_position": int(pos)}


def get_request(conn: sqlite3.Connection, request_id: str) -> dict | None:
    """Fetch one data_requests row as a dict, or None."""
    cur = conn.execute(
        "SELECT * FROM data_requests WHERE request_id = ?", (request_id,))
    row = cur.fetchone()
    return _row_to_dict(row, cur) if row else None


def next_pending_request(conn: sqlite3.Connection) -> dict | None:
    """Highest-priority (then oldest) pending request, or None."""
    cur = conn.execute(
        """
        SELECT * FROM data_requests WHERE status = 'pending'
        ORDER BY priority DESC, created_at ASC LIMIT 1
        """
    )
    row = cur.fetchone()
    return _row_to_dict(row, cur) if row else None
