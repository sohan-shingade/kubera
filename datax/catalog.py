"""datax.catalog — data_catalog + listings (PIT) tables.

Per KUBERA_V2_DESIGN.md §1 ("Data Catalog" / "Point-in-Time Universe"), these
are metadata tables that live in the **main ledger** (`firm/ledger.db`), not
`firm/market_data.db` — bulk time-series stays in market_data.db, dataset
metadata + the PIT listings universe stay with the rest of the operational
state. Neither table existed anywhere in the schema before P3-KMD (`kub
market add`); this module is their first writer.

Both operations are idempotent so `kub market add` can be re-run safely:
`register_dataset` upserts by `dataset_id`; `register_listing` inserts
(market, venue, listed_at) and no-ops on repeat via the primary key.
"""
from __future__ import annotations

import sqlite3


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create data_catalog + listings if absent. Idempotent.

    NOTE (board #22): these tables are now part of the numbered migration
    flow — migration 14 in orchestrator/migrations.py is the source of
    truth for their schemas (and orchestrator/ledger.py's SCHEMA mirrors
    them for fresh installs). This lazy path remains only as a safety net
    for callers hitting a DB that predates migration 14; any schema change
    MUST go through a new numbered migration and be reflected in all three
    places.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS data_catalog (
            dataset_id      TEXT PRIMARY KEY,
            name            TEXT,
            description     TEXT,
            source          TEXT,
            asset_class     TEXT,
            frequency       TEXT,
            start_date      TEXT,
            end_date        TEXT,
            update_schedule TEXT,
            duckdb_table    TEXT,
            schema          TEXT,
            row_count       INTEGER,
            quality_score   REAL,
            quality_notes   TEXT,
            pit_verified    BOOLEAN,
            last_qa_at      TEXT,
            status          TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS listings (
            market       TEXT NOT NULL,
            venue        TEXT NOT NULL,
            listed_at    TEXT NOT NULL,
            delisted_at  TEXT,
            PRIMARY KEY (market, venue, listed_at)
        )
        """
    )


def register_dataset(
    conn: sqlite3.Connection,
    *,
    dataset_id: str,
    name: str,
    description: str,
    source: str,
    asset_class: str,
    frequency: str,
    start_date: str,
    end_date: str,
    update_schedule: str,
    duckdb_table: str,
    schema: str,
    row_count: int,
    quality_score: float | None = None,
    quality_notes: str | None = None,
    pit_verified: bool = False,
    last_qa_at: str | None = None,
    status: str = "active",
) -> None:
    """Upsert a data_catalog row by dataset_id. Re-registering the same
    dataset_id updates the existing row in place (no duplicates)."""
    conn.execute(
        """
        INSERT INTO data_catalog (
            dataset_id, name, description, source, asset_class, frequency,
            start_date, end_date, update_schedule, duckdb_table, schema,
            row_count, quality_score, quality_notes, pit_verified, last_qa_at, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(dataset_id) DO UPDATE SET
            name = excluded.name,
            description = excluded.description,
            source = excluded.source,
            asset_class = excluded.asset_class,
            frequency = excluded.frequency,
            start_date = excluded.start_date,
            end_date = excluded.end_date,
            update_schedule = excluded.update_schedule,
            duckdb_table = excluded.duckdb_table,
            schema = excluded.schema,
            row_count = excluded.row_count,
            quality_score = excluded.quality_score,
            quality_notes = excluded.quality_notes,
            pit_verified = excluded.pit_verified,
            last_qa_at = excluded.last_qa_at,
            status = excluded.status
        """,
        (
            dataset_id, name, description, source, asset_class, frequency,
            start_date, end_date, update_schedule, duckdb_table, schema,
            row_count, quality_score, quality_notes, pit_verified, last_qa_at, status,
        ),
    )


def register_listing(
    conn: sqlite3.Connection,
    *,
    market: str,
    venue: str,
    listed_at: str,
    delisted_at: str | None = None,
) -> None:
    """Insert a PIT listings row. Re-adding the same (market, venue,
    listed_at) is a no-op (primary-key conflict ignored)."""
    conn.execute(
        """
        INSERT OR IGNORE INTO listings (market, venue, listed_at, delisted_at)
        VALUES (?, ?, ?, ?)
        """,
        (market, venue, listed_at, delisted_at),
    )
