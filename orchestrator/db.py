"""DB connection shim — picks SQLite (laptop) or libSQL (cloud) based on
environment.

Local: `sqlite3.connect(path)` — unchanged.
Cloud: a sqlite3-shaped wrapper around `libsql_client` (pure-Python HTTP
       client; serverless-friendly, no Rust binding).

Activated when `TURSO_DATABASE_URL` is set. Cloud is read-only; the
laptop is the canonical writer.
"""
from __future__ import annotations

import os
import re
import sqlite3
from typing import Any


def _turso_enabled() -> bool:
    return bool(os.environ.get("TURSO_DATABASE_URL"))


def connect(path: Any):
    """Drop-in replacement for sqlite3.connect(path).

    On Turso, every libSQL call is an HTTP round trip (~100-300ms cold).
    A single page render can fire 30+ queries across cockpit zones, which
    accumulated into multi-second home loads. We reuse one libSQL client
    per Flask request via flask.g, so the HTTP session stays warm and
    only the first query pays the connection cost.

    Outside a Flask request (CLI, scheduler, tests) we always make a
    fresh connection.
    """
    if _turso_enabled():
        try:
            from flask import g, has_request_context  # type: ignore[import-not-found]
            if has_request_context():
                cached = getattr(g, "_kubera_libsql_conn", None)
                if cached is not None:
                    return cached
                conn = _LibSqlConnection()
                # Mark as pooled — close() becomes a no-op so callers'
                # `finally: conn.close()` doesn't tear down the shared
                # connection mid-request. Real teardown happens at
                # request end via teardown_appcontext (registered in
                # dashboard.create_app).
                conn._pooled = True  # type: ignore[attr-defined]
                g._kubera_libsql_conn = conn
                return conn
        except Exception:
            pass
        return _LibSqlConnection()
    return sqlite3.connect(path)


def _to_https(url: str) -> str:
    """libsql:// URLs are equivalent to https:// for the HTTP client."""
    if url.startswith("libsql://"):
        return "https://" + url[len("libsql://"):]
    return url


def _qmark_to_named(sql: str, params: Any):
    """libsql_client.execute accepts a list/tuple for ? placeholders, but
    sqlite3 also allows dict for :name placeholders. Pass through both."""
    if params is None:
        return sql, []
    return sql, list(params) if not isinstance(params, dict) else params


class _LibSqlConnection:
    """sqlite3.Connection-shaped wrapper around libsql_client (HTTP).

    Supports row_factory assignment, iterable cursors, sqlite3.Row-style
    named column access. Writes are accepted by the remote DB if the
    auth token has write privilege; on Vercel we treat the deploy as
    read-only.
    """

    def __init__(self) -> None:
        import libsql_client  # type: ignore[import-not-found]
        url = _to_https(os.environ["TURSO_DATABASE_URL"].strip())
        token = os.environ.get("TURSO_AUTH_TOKEN", "").strip()
        self._client = libsql_client.create_client_sync(url=url, auth_token=token)
        # Public attribute matched by callers.
        self.row_factory = None

    def execute(self, sql: str, params: Any = ()):
        sql, p = _qmark_to_named(sql, params)
        rs = self._client.execute(sql, p)
        return _LibSqlCursor(rs, self.row_factory)

    def cursor(self):
        return _DeferredCursor(self)

    def commit(self) -> None:
        # No-op: libsql_client autocommits per execute.
        pass

    def rollback(self) -> None:
        pass

    def close(self) -> None:
        # When pooled per-request (see connect()), close is a no-op so the
        # shared connection survives across `with L.ledger()` blocks.
        # Real teardown lives in dashboard.create_app's teardown hook.
        if getattr(self, "_pooled", False):
            return
        try:
            self._client.close()
        except Exception:
            pass

    def _force_close(self) -> None:
        try:
            self._client.close()
        except Exception:
            pass


class _DeferredCursor:
    """For callers that do `cur = conn.cursor(); cur.execute(...)`. Most of
    this codebase calls `conn.execute(...)` directly so this is rare."""

    def __init__(self, conn: _LibSqlConnection):
        self._conn = conn
        self._last: _LibSqlCursor | None = None

    def execute(self, sql: str, params: Any = ()):
        self._last = self._conn.execute(sql, params)
        return self._last

    def fetchone(self):
        return self._last.fetchone() if self._last else None

    def fetchall(self):
        return self._last.fetchall() if self._last else []

    def __iter__(self):
        return iter(self._last or [])

    def close(self):
        pass


class _LibSqlCursor:
    """Iterable cursor that wraps libsql_client ResultSet rows."""

    def __init__(self, rs, row_factory):
        self._rs = rs
        self._cols = list(rs.columns) if rs.columns else []
        self._rows = list(rs.rows) if rs.rows else []
        self._idx = 0
        self._row_factory = row_factory

    def _wrap(self, row):
        if row is None:
            return None
        if self._row_factory is sqlite3.Row:
            return _LibSqlRow(self._cols, row)
        return tuple(row)

    def fetchone(self):
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return self._wrap(row)

    def fetchall(self):
        rows = self._rows[self._idx:]
        self._idx = len(self._rows)
        return [self._wrap(r) for r in rows]

    def __iter__(self):
        while self._idx < len(self._rows):
            yield self._wrap(self._rows[self._idx])
            self._idx += 1

    def close(self):
        pass

    @property
    def description(self):
        return [(c, None, None, None, None, None, None) for c in self._cols]


class _LibSqlRow:
    """sqlite3.Row-like: int + column-name access."""

    __slots__ = ("_cols", "_vals")

    def __init__(self, cols, vals):
        self._cols = cols
        # libsql_client.Row supports tuple iteration AND dict-style access.
        self._vals = tuple(vals)

    def __getitem__(self, k):
        if isinstance(k, int):
            return self._vals[k]
        try:
            return self._vals[self._cols.index(k)]
        except ValueError as e:
            raise IndexError(f"no such column: {k}") from e

    def __iter__(self):
        return iter(self._vals)

    def __len__(self):
        return len(self._vals)

    def keys(self):
        return list(self._cols)

    def __contains__(self, k):
        return k in self._cols
