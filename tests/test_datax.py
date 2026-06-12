"""P0.8 — datax package tests (market-data backfill for Hyperliquid).

Tests-first (CLAUDE.md bug loop). All tests use temp DBs and monkeypatched
HTTP — NO real network calls are made.

Cases covered:
  - store: WAL pragmas, schema idempotency, upsert deduplication
  - hl_api: pagination loop terminates + stitches pages across two HTTP calls
  - hl_api: string→float conversion on OHLCV fields
  - hl_api: top_perps ranking by dayNtlVlm and exclusion of delisted
  - backfill: per-coin progress, backfill_log written, idempotency (no dup rows)
  - qa: gap detection finds a planted missing hour; returns nonzero-like result
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mk_candle(t_open: int, close: float = 100.0) -> dict:
    """Return a raw HL candle dict (strings for OHLCV, as the API returns)."""
    return {
        "T": t_open + 3_600_000,  # t_close = t_open + 1h
        "t": t_open,
        "o": str(close),
        "h": str(close + 1),
        "l": str(close - 1),
        "c": str(close),
        "v": "500.0",
        "n": 42,
        "i": "1h",
        "s": "BTC",
    }


def _mk_funding(time_ms: int, rate: float = 0.0001) -> dict:
    return {
        "coin": "BTC",
        "time": time_ms,
        "fundingRate": str(rate),
        "premium": "0.0002",
    }


# ---------------------------------------------------------------------------
# store.py tests
# ---------------------------------------------------------------------------


class TestStore:
    def test_wal_pragma_set(self, tmp_path):
        from datax.store import connect, init_schema

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)
        row = conn.execute("PRAGMA journal_mode").fetchone()
        assert row[0] == "wal"

    def test_busy_timeout_set(self, tmp_path):
        from datax.store import connect, init_schema

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)
        row = conn.execute("PRAGMA busy_timeout").fetchone()
        assert int(row[0]) >= 5000

    def test_schema_idempotent(self, tmp_path):
        """init_schema called twice should not raise."""
        from datax.store import connect, init_schema

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)
        init_schema(conn)  # second call must not raise
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"candles", "funding", "backfill_log"} <= tables

    def test_upsert_candle_idempotency(self, tmp_path):
        """Inserting the same candle twice results in exactly one row."""
        from datax.store import connect, init_schema, upsert_candles

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        candle = {
            "coin": "BTC",
            "interval": "1h",
            "t_open": 1_000_000,
            "open": 30000.0,
            "high": 30100.0,
            "low": 29900.0,
            "close": 30050.0,
            "volume": 100.0,
            "trade_count": 500,
        }
        upsert_candles(conn, [candle])
        upsert_candles(conn, [candle])  # second insert

        count = conn.execute("SELECT COUNT(*) FROM candles").fetchone()[0]
        assert count == 1

    def test_upsert_funding_idempotency(self, tmp_path):
        from datax.store import connect, init_schema, upsert_funding

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        row = {"coin": "BTC", "time": 1_000_000, "funding_rate": 0.0001, "premium": 0.0002}
        upsert_funding(conn, [row])
        upsert_funding(conn, [row])

        count = conn.execute("SELECT COUNT(*) FROM funding").fetchone()[0]
        assert count == 1


# ---------------------------------------------------------------------------
# hl_api.py tests
# ---------------------------------------------------------------------------


class TestHlApi:
    def _make_info_mock(self, pages: list):
        """
        pages is a list of lists. The mock returns pages[i] for the i-th call.
        After pages are exhausted it returns [].
        """
        call_count = 0
        pages_copy = list(pages)

        def fake_info(payload):
            nonlocal call_count
            if call_count < len(pages_copy):
                result = pages_copy[call_count]
            else:
                result = []
            call_count += 1
            return result

        return fake_info

    def test_string_to_float_conversion(self):
        """candle_snapshot must convert string OHLCV fields to float."""
        from datax import hl_api

        t0 = 1_700_000_000_000
        raw_page = [_mk_candle(t0)]

        with patch.object(hl_api, "info", return_value=raw_page):
            result = hl_api.candle_snapshot("BTC", "1h", t0, t0 + 3_600_000)

        assert isinstance(result[0]["close"], float)
        assert isinstance(result[0]["volume"], float)
        assert isinstance(result[0]["open"], float)

    def test_pagination_terminates_and_stitches(self):
        """
        candle_snapshot must paginate: if page 1 returns N candles whose last
        t >= end, pagination stops; total result = sum of pages.
        We simulate two pages:
          page 1: 3 candles ending at t0+2h
          page 2: 2 candles ending at t0+4h (past requested end)
        Result must contain all 5 candles (dedup by t_open via dict).
        """
        from datax import hl_api

        t0 = 1_700_000_000_000
        hour = 3_600_000
        end = t0 + 5 * hour

        page1 = [_mk_candle(t0 + i * hour) for i in range(3)]
        page2 = [_mk_candle(t0 + (i + 3) * hour) for i in range(2)]

        call_args = []

        def fake_info(payload):
            call_args.append(payload)
            if not call_args or len(call_args) == 1:
                return page1
            return page2

        with patch.object(hl_api, "info", side_effect=fake_info):
            result = hl_api.candle_snapshot("BTC", "1h", t0, end)

        # All 5 unique t_open values present
        t_opens = {r["t_open"] for r in result}
        assert len(t_opens) == 5
        assert len(result) == 5

    def test_pagination_stops_when_empty(self):
        """If the API returns [], pagination must stop (no infinite loop)."""
        from datax import hl_api

        t0 = 1_700_000_000_000
        call_count = 0

        def fake_info(payload):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return [_mk_candle(t0)]
            return []  # empty on second call → stop

        with patch.object(hl_api, "info", side_effect=fake_info):
            result = hl_api.candle_snapshot("BTC", "1h", t0, t0 + 10 * 3_600_000)

        assert call_count == 2
        assert len(result) == 1

    def test_top_perps_ranking_by_volume(self):
        """top_perps must return coins sorted desc by dayNtlVlm, top-N."""
        from datax import hl_api

        universe = [{"name": "BTC"}, {"name": "ETH"}, {"name": "SOL"}, {"name": "ARB"}]
        ctxs = [
            {"dayNtlVlm": "1000.0"},
            {"dayNtlVlm": "5000.0"},
            {"dayNtlVlm": "100.0"},
            {"dayNtlVlm": "2000.0"},
        ]
        mock_response = [{"universe": universe}, ctxs]

        with patch.object(hl_api, "info", return_value=mock_response):
            result = hl_api.top_perps(n=3)

        assert result == ["ETH", "ARB", "BTC"]

    def test_top_perps_excludes_delisted(self):
        """top_perps must exclude coins with dayNtlVlm == 0 or missing."""
        from datax import hl_api

        universe = [{"name": "BTC"}, {"name": "DEAD"}, {"name": "ETH"}]
        ctxs = [
            {"dayNtlVlm": "9999.0"},
            {"dayNtlVlm": "0.0"},  # delisted / zero volume
            {"dayNtlVlm": "8888.0"},
        ]
        mock_response = [{"universe": universe}, ctxs]

        with patch.object(hl_api, "info", return_value=mock_response):
            result = hl_api.top_perps(n=10)

        assert "DEAD" not in result

    def test_funding_pagination_terminates(self):
        """funding_history paginates by advancing startTime past last time."""
        from datax import hl_api

        t0 = 1_700_000_000_000
        hour = 3_600_000

        page1 = [_mk_funding(t0 + i * hour) for i in range(3)]

        call_count = 0

        def fake_info(payload):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return page1
            return []

        with patch.object(hl_api, "info", side_effect=fake_info):
            result = hl_api.funding_history("BTC", t0, t0 + 10 * hour)

        assert call_count == 2
        assert len(result) == 3
        assert isinstance(result[0]["funding_rate"], float)


# ---------------------------------------------------------------------------
# backfill.py tests
# ---------------------------------------------------------------------------


class TestBackfill:
    def _make_candle_pages(self, coin, start_ms, n_hours=5):
        hour = 3_600_000
        return [_mk_candle(start_ms + i * hour) for i in range(n_hours)]

    def test_backfill_log_written(self, tmp_path):
        """After backfill, backfill_log must have one row per coin+kind."""
        from datax import hl_api, backfill
        from datax.store import connect, init_schema

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        t0 = 1_700_000_000_000
        hour = 3_600_000
        candles = [_mk_candle(t0 + i * hour) for i in range(3)]
        funding = [_mk_funding(t0 + i * hour) for i in range(3)]

        def fake_candle_snapshot(coin, interval, start, end):
            return [
                {
                    "coin": coin,
                    "interval": interval,
                    "t_open": c["t"],
                    "open": float(c["o"]),
                    "high": float(c["h"]),
                    "low": float(c["l"]),
                    "close": float(c["c"]),
                    "volume": float(c["v"]),
                    "trade_count": c["n"],
                }
                for c in candles
            ]

        def fake_funding_history(coin, start, end):
            return [
                {
                    "coin": coin,
                    "time": f["time"],
                    "funding_rate": float(f["fundingRate"]),
                    "premium": float(f["premium"]),
                }
                for f in funding
            ]

        with (
            patch.object(hl_api, "candle_snapshot", side_effect=fake_candle_snapshot),
            patch.object(hl_api, "funding_history", side_effect=fake_funding_history),
        ):
            backfill.run_backfill(
                conn=conn,
                coins=["BTC"],
                do_candles=True,
                do_funding=True,
                candle_start_ms=t0,
                candle_end_ms=t0 + 3 * hour,
                funding_start_ms=t0,
                funding_end_ms=t0 + 3 * hour,
            )

        rows = conn.execute("SELECT * FROM backfill_log").fetchall()
        kinds = {r["kind"] for r in rows}
        assert "candles" in kinds
        assert "funding" in kinds
        # at least one row per kind
        assert sum(1 for r in rows if r["kind"] == "candles") >= 1
        assert sum(1 for r in rows if r["kind"] == "funding") >= 1

    def test_backfill_idempotency(self, tmp_path):
        """Running backfill twice with same data must not duplicate candle rows."""
        from datax import hl_api, backfill
        from datax.store import connect, init_schema

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        t0 = 1_700_000_000_000
        hour = 3_600_000

        def fake_candle_snapshot(coin, interval, start, end):
            return [
                {
                    "coin": coin,
                    "interval": "1h",
                    "t_open": t0 + i * hour,
                    "open": 100.0,
                    "high": 101.0,
                    "low": 99.0,
                    "close": 100.5,
                    "volume": 50.0,
                    "trade_count": 10,
                }
                for i in range(3)
            ]

        with patch.object(hl_api, "candle_snapshot", side_effect=fake_candle_snapshot):
            backfill.run_backfill(
                conn=conn,
                coins=["BTC"],
                do_candles=True,
                do_funding=False,
                candle_start_ms=t0,
                candle_end_ms=t0 + 3 * hour,
            )
        with patch.object(hl_api, "candle_snapshot", side_effect=fake_candle_snapshot):
            backfill.run_backfill(
                conn=conn,
                coins=["BTC"],
                do_candles=True,
                do_funding=False,
                candle_start_ms=t0,
                candle_end_ms=t0 + 3 * hour,
            )

        count = conn.execute("SELECT COUNT(*) FROM candles").fetchone()[0]
        assert count == 3  # not 6


# ---------------------------------------------------------------------------
# qa.py tests
# ---------------------------------------------------------------------------


class TestQa:
    def test_gap_detection_finds_planted_gap(self, tmp_path):
        """qa must report a gap if an expected hourly candle is missing."""
        from datax.store import connect, init_schema, upsert_candles
        from datax import qa

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        hour = 3_600_000
        t0 = 1_700_000_000_000
        # Insert hours 0,1,2,4 — skip hour 3 (planted gap)
        candles = [
            {
                "coin": "BTC",
                "interval": "1h",
                "t_open": t0 + i * hour,
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.0,
                "volume": 50.0,
                "trade_count": 10,
            }
            for i in [0, 1, 2, 4]
        ]
        upsert_candles(conn, candles)

        report = qa.run_qa(conn, coins=["BTC"], intervals=["1h"])

        assert report["BTC"]["1h"]["gaps"] >= 1

    def test_no_gap_when_complete(self, tmp_path):
        """qa must report 0 gaps for a complete hourly series."""
        from datax.store import connect, init_schema, upsert_candles
        from datax import qa

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        hour = 3_600_000
        t0 = 1_700_000_000_000
        candles = [
            {
                "coin": "BTC",
                "interval": "1h",
                "t_open": t0 + i * hour,
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.0,
                "volume": 50.0,
                "trade_count": 10,
            }
            for i in range(5)
        ]
        upsert_candles(conn, candles)

        report = qa.run_qa(conn, coins=["BTC"], intervals=["1h"])

        assert report["BTC"]["1h"]["gaps"] == 0

    def test_zero_price_detected(self, tmp_path):
        """qa must flag a candle with zero close price."""
        from datax.store import connect, init_schema, upsert_candles
        from datax import qa

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        hour = 3_600_000
        t0 = 1_700_000_000_000
        candles = [
            {
                "coin": "BTC",
                "interval": "1h",
                "t_open": t0,
                "open": 0.0,  # zero price — bad
                "high": 0.0,
                "low": 0.0,
                "close": 0.0,
                "volume": 0.0,
                "trade_count": 0,
            }
        ]
        upsert_candles(conn, candles)

        report = qa.run_qa(conn, coins=["BTC"], intervals=["1h"])
        assert report["BTC"]["1h"]["zero_price_rows"] >= 1

    def test_hard_failure_exit_code(self, tmp_path):
        """run_qa must set hard_failure=True when gaps exceed the threshold
        (rule recalibrated 2026-06-12: > max(24, 5% of span); a single benign
        gap is soft — see TestQaHardFailureThreshold)."""
        from datax.store import connect, init_schema, upsert_candles
        from datax import qa

        db_path = tmp_path / "md.db"
        conn = connect(db_path)
        init_schema(conn)

        hour = 3_600_000
        t0 = 1_700_000_000_000
        # 10 present candles spread over 60 hours → 50 missing hours, far past
        # both the absolute floor (24) and the 5% fraction → hard failure.
        candles = [
            {
                "coin": "BTC",
                "interval": "1h",
                "t_open": t0 + i * hour,
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.0,
                "volume": 50.0,
                "trade_count": 10,
            }
            for i in range(0, 60, 6)  # hours 0,6,...,54 → 9 intervals x 5 missing = 45 gaps
        ]
        upsert_candles(conn, candles)

        report = qa.run_qa(conn, coins=["BTC"], intervals=["1h"])
        assert report["BTC"]["1h"]["gaps"] == 45
        assert report["_meta"]["hard_failure"] is True


def test_resample_1s_to_1h():
    """reservoir_backfill: 1s rows -> 1h OHLCV. open=first, close=last,
    high=max, low=min, volume/trade_count=sum; hour bucket = floor to hour."""
    import pandas as pd
    from datax.reservoir_backfill import resample_1s_to_1h

    h = 1722412800000  # 2024-07-31T08:00:00Z exactly on the hour
    df = pd.DataFrame([
        # coin, timestamp(ms), o, h, l, c, v, n  — two seconds in same hour, out of order
        {"coin": "BTC", "timestamp": h + 5000, "open": 101.0, "high": 102.0, "low": 100.5, "close": 101.5, "volume": 2.0, "trade_count": 4},
        {"coin": "BTC", "timestamp": h + 1000, "open": 100.0, "high": 100.8, "low": 99.0, "close": 100.5, "volume": 1.0, "trade_count": 3},
        # different hour
        {"coin": "BTC", "timestamp": h + 3600_000 + 1000, "open": 105.0, "high": 106.0, "low": 104.0, "close": 105.5, "volume": 5.0, "trade_count": 7},
        # different coin, same hour
        {"coin": "ETH", "timestamp": h + 2000, "open": 50.0, "high": 51.0, "low": 49.0, "close": 50.5, "volume": 10.0, "trade_count": 2},
    ])
    out = resample_1s_to_1h(df)
    btc_h1 = next(r for r in out if r["coin"] == "BTC" and r["t_open"] == h)
    assert btc_h1["open"] == 100.0      # earliest second's open
    assert btc_h1["close"] == 101.5     # latest second's close
    assert btc_h1["high"] == 102.0 and btc_h1["low"] == 99.0
    assert btc_h1["volume"] == 3.0 and btc_h1["trade_count"] == 7
    assert btc_h1["interval"] == "1h"
    assert {r["t_open"] for r in out if r["coin"] == "BTC"} == {h, h + 3600_000}
    assert len([r for r in out if r["coin"] == "ETH"]) == 1


def test_resample_handles_datetime64_timestamps():
    """Regression (2026-06-12): real Reservoir parquet stores `timestamp` as
    datetime64, not int ms — resample must normalize before bucketing."""
    import pandas as pd
    from datax.reservoir_backfill import resample_1s_to_1h

    h = 1722412800000
    df = pd.DataFrame([
        {"coin": "BTC", "timestamp": pd.Timestamp(h + 1000, unit="ms", tz="UTC"),
         "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1.0, "trade_count": 3},
        {"coin": "BTC", "timestamp": pd.Timestamp(h + 5000, unit="ms", tz="UTC"),
         "open": 101.0, "high": 102.0, "low": 100.0, "close": 101.5, "volume": 2.0, "trade_count": 4},
    ])
    out = resample_1s_to_1h(df)
    assert len(out) == 1
    assert out[0]["t_open"] == h and out[0]["open"] == 100.0 and out[0]["close"] == 101.5


def test_resample_handles_decimal_columns():
    """Regression (2026-06-12): Reservoir parquet uses decimal type for
    OHLCV — resample output must be plain float/int (sqlite3-bindable)."""
    from decimal import Decimal
    import pandas as pd
    from datax.reservoir_backfill import resample_1s_to_1h

    h = 1722412800000
    df = pd.DataFrame([
        {"coin": "BTC", "timestamp": h + 1000,
         "open": Decimal("100.0"), "high": Decimal("101.0"), "low": Decimal("99.0"),
         "close": Decimal("100.5"), "volume": Decimal("1.5"), "trade_count": 3},
    ])
    out = resample_1s_to_1h(df)
    r = out[0]
    for k in ("open", "high", "low", "close", "volume"):
        assert type(r[k]) is float, f"{k} is {type(r[k])}"
    assert type(r["trade_count"]) is int


def test_resample_handles_datetime64_seconds_resolution():
    """Regression (2026-06-12): real Reservoir parquet is datetime64[s] —
    naive astype(int64) yields SECONDS, ms-bucketing collapsed to 1970."""
    import pandas as pd
    from datax.reservoir_backfill import resample_1s_to_1h

    h = 1722412800000
    df = pd.DataFrame([
        {"coin": "BTC", "timestamp": pd.Timestamp(h + 1000, unit="ms"),
         "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1.0, "trade_count": 3},
    ])
    df["timestamp"] = df["timestamp"].astype("datetime64[s]")  # seconds resolution
    out = resample_1s_to_1h(df)
    assert out[0]["t_open"] == h, f"got {out[0]['t_open']} (1970 bug = seconds treated as ms)"


class TestQaHardFailureThreshold:
    """Recalibrated 2026-06-12: real HL data has benign gaps (venue outages,
    thin-coin no-trade hours — median 9/coin over 10.5 months). Hard failure
    = zero/negative prices, or gaps > max(24, 5% of candle_count)."""

    def _db_with_hours(self, tmp_path, n_hours, missing=(), zero_at=None):
        from datax import store
        conn = store.connect(tmp_path / "m.db")
        store.init_schema(conn)
        base = 1722412800000
        rows = []
        for i in range(n_hours):
            if i in missing:
                continue
            px = 0.0 if i == zero_at else 100.0
            rows.append({"coin": "X", "interval": "1h", "t_open": base + i * 3600000,
                         "open": px, "high": px, "low": px, "close": px,
                         "volume": 1.0, "trade_count": 1})
        store.upsert_candles(conn, rows)
        return conn

    def test_small_gap_count_is_soft(self, tmp_path):
        from datax.qa import run_qa
        conn = self._db_with_hours(tmp_path, 1000, missing={3, 500, 700})
        report = run_qa(conn)
        assert report["X"]["1h"]["gaps"] == 3
        assert report["_meta"]["hard_failure"] is False

    def test_gap_fraction_over_5pct_is_hard(self, tmp_path):
        from datax.qa import run_qa
        conn = self._db_with_hours(tmp_path, 1000, missing=set(range(100, 180)))
        report = run_qa(conn)
        assert report["_meta"]["hard_failure"] is True

    def test_zero_price_is_hard(self, tmp_path):
        from datax.qa import run_qa
        conn = self._db_with_hours(tmp_path, 100, zero_at=50)
        report = run_qa(conn)
        assert report["_meta"]["hard_failure"] is True
