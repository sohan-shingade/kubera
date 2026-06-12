"""datax.store — SQLite connection factory and schema for market_data.db.

Mirrors orchestrator/ledger.py _connect pattern without importing it.
Separate DB: bulk OHLCV + funding data stays out of the operational ledger.

Tables
------
candles(coin, interval, t_open, open, high, low, close, volume, trade_count)
  PK: (coin, interval, t_open)
funding(coin, time, funding_rate, premium)
  PK: (coin, time)
backfill_log(source, coin, kind, from_ts, to_ts, rows, fetched_at)
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

MARKET_DATA_PATH = Path(__file__).parent.parent / "firm" / "market_data.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS candles (
    coin        TEXT    NOT NULL,
    interval    TEXT    NOT NULL,
    t_open      INTEGER NOT NULL,
    open        REAL    NOT NULL,
    high        REAL    NOT NULL,
    low         REAL    NOT NULL,
    close       REAL    NOT NULL,
    volume      REAL    NOT NULL,
    trade_count INTEGER NOT NULL,
    PRIMARY KEY (coin, interval, t_open)
);

CREATE TABLE IF NOT EXISTS funding (
    coin         TEXT    NOT NULL,
    time         INTEGER NOT NULL,
    funding_rate REAL    NOT NULL,
    premium      REAL    NOT NULL,
    PRIMARY KEY (coin, time)
);

CREATE TABLE IF NOT EXISTS backfill_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    source     TEXT    NOT NULL,
    coin       TEXT    NOT NULL,
    kind       TEXT    NOT NULL,
    from_ts    INTEGER NOT NULL,
    to_ts      INTEGER NOT NULL,
    rows       INTEGER NOT NULL,
    fetched_at TEXT    NOT NULL
);
"""


def connect(path: Path | str = MARKET_DATA_PATH) -> sqlite3.Connection:
    """Open a market_data connection with standard pragmas.

    - journal_mode=WAL: concurrent readers don't block a writer
    - busy_timeout=5000: absorbs brief lock contention
    - row_factory=sqlite3.Row: name-based column access
    """
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create tables if they don't exist (idempotent)."""
    conn.executescript(_SCHEMA)
    conn.commit()


def upsert_candles(conn: sqlite3.Connection, candles: Sequence[dict]) -> int:
    """Insert or replace candle rows. Returns number of rows affected."""
    if not candles:
        return 0
    conn.executemany(
        """INSERT OR REPLACE INTO candles
           (coin, interval, t_open, open, high, low, close, volume, trade_count)
           VALUES (:coin, :interval, :t_open, :open, :high, :low, :close, :volume, :trade_count)
        """,
        candles,
    )
    conn.commit()
    return len(candles)


def upsert_funding(conn: sqlite3.Connection, rows: Sequence[dict]) -> int:
    """Insert or replace funding rows. Returns number of rows affected."""
    if not rows:
        return 0
    conn.executemany(
        """INSERT OR REPLACE INTO funding
           (coin, time, funding_rate, premium)
           VALUES (:coin, :time, :funding_rate, :premium)
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def log_backfill(
    conn: sqlite3.Connection,
    *,
    source: str,
    coin: str,
    kind: str,
    from_ts: int,
    to_ts: int,
    rows: int,
) -> None:
    """Append a row to backfill_log."""
    fetched_at = datetime.now(tz=timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO backfill_log (source, coin, kind, from_ts, to_ts, rows, fetched_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (source, coin, kind, from_ts, to_ts, rows, fetched_at),
    )
    conn.commit()
