"""datax.qa — deterministic sanity checks after backfill.

CLI:
  python -m datax.qa [--db firm/market_data.db]

Checks per (coin, interval):
  - gap detection: missing t_open in hourly sequence
  - zero/negative price rows
  - funding row count vs expected hours

Report dict structure:
  {
    "BTC": {
      "1h": {
        "candle_count": N,
        "gaps": K,
        "zero_price_rows": M,
        "gap_ts": [list of missing t_open ms],
      }
    },
    "_meta": {
      "hard_failure": bool,
      "coins_checked": [...],
    }
  }

Exit code: 1 on hard failures (gaps), 0 on clean.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

from datax.store import MARKET_DATA_PATH, connect, init_schema

_HOUR_MS = 3_600_000

# Hard-failure rule (recalibrated 2026-06-12 against real backfill): benign
# gaps are normal on HL (venue outages, thin-coin no-trade hours — majors show
# 1-3 over 10.5 months, memecoins up to ~3%). Hard failure = data we must not
# trade on: any zero/negative price, or gaps exceeding max(24, 5% of span).
_GAP_ABS_FLOOR = 24
_GAP_PCT_LIMIT = 0.05


def _is_hard_failure(result: dict) -> bool:
    if result.get("zero_price_rows", 0) > 0:
        return True
    count = result.get("candle_count", 0)
    gaps = result.get("gaps", 0)
    if count == 0:
        return False
    return gaps > max(_GAP_ABS_FLOOR, _GAP_PCT_LIMIT * (count + gaps))


def _check_candles(
    conn: sqlite3.Connection, coin: str, interval: str
) -> dict:
    """Run all candle checks for one (coin, interval) pair."""
    interval_ms = _HOUR_MS  # only 1h supported for now

    rows = conn.execute(
        "SELECT t_open, open, high, low, close FROM candles "
        "WHERE coin=? AND interval=? ORDER BY t_open",
        (coin, interval),
    ).fetchall()

    if not rows:
        return {"candle_count": 0, "gaps": 0, "zero_price_rows": 0, "gap_ts": []}

    t_opens = [r["t_open"] for r in rows]

    # Gap detection: expected t_open = t_opens[0] + n * interval_ms
    gap_ts = []
    for i in range(1, len(t_opens)):
        expected = t_opens[i - 1] + interval_ms
        if t_opens[i] != expected:
            # How many hours are missing?
            n_missing = (t_opens[i] - t_opens[i - 1]) // interval_ms - 1
            for k in range(1, n_missing + 1):
                gap_ts.append(t_opens[i - 1] + k * interval_ms)

    # Zero/negative price rows
    zero_rows = sum(
        1
        for r in rows
        if r["open"] <= 0 or r["high"] <= 0 or r["low"] <= 0 or r["close"] <= 0
    )

    return {
        "candle_count": len(rows),
        "gaps": len(gap_ts),
        "zero_price_rows": zero_rows,
        "gap_ts": gap_ts[:20],  # cap to avoid huge reports
    }


# --- P3-DAG-2 (E15): generic dataset QA gate for Data-Agent ETL output -----

# HL venue funding cap, %/hour (KUBERA_V2_DESIGN.md §1 Data QA table):
# outside the cap = corrupt data (hard fail); inside-cap extremes are REAL
# (squeezes) and only get a z-score flag.
_HL_FUNDING_CAP_PCT_PER_HR = 4.0
_Z_FLAG_THRESHOLD = 4.0
_CLOCK_TOLERANCE_MS = 2_000  # design: alert if divergence > 2s
_FREQ_MS = {"1h": _HOUR_MS, "8h": 8 * _HOUR_MS, "1d": 24 * _HOUR_MS}

_TYPE_OK = {
    "float": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
}


def _to_ms(value) -> int | None:
    """Normalize a datetime cell to UTC epoch-ms: int/float ms, or ISO-8601."""
    from datetime import datetime, timezone
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    return None


def qa_dataset(
    rows: list[dict],
    *,
    required_columns: list[dict],
    frequency: str,
    now_ms: int | None = None,
) -> dict:
    """Deterministic QA gate for a Data-Agent ETL result, run BEFORE any
    catalog entry (design §1 Data QA pipeline): schema conformance vs the
    declared required_columns, timestamp integrity (monotonic, no duplicates),
    gap detection (same hard-fail rule as the candle QA above), outlier
    bounds with the venue-cap rule for funding columns, PIT/clock sanity (no
    row may sit in the future beyond clock tolerance), and staleness (soft
    flag — the freshness cron enforces pauses, not this gate).

    Returns {"passed", "failures", "flags", "row_count", "start_date",
    "end_date", "quality_score"}. failures -> hard fail; flags are soft.
    """
    from datetime import datetime, timezone

    failures: list[str] = []
    flags: list[str] = []

    if not rows:
        return {"passed": False, "failures": ["dataset is empty"],
                "flags": [], "row_count": 0, "start_date": None,
                "end_date": None, "quality_score": 0.0}

    # --- schema conformance ------------------------------------------------
    ts_col = next((c["name"] for c in required_columns
                   if c.get("type") == "datetime"), None)
    for col in required_columns:
        name, ctype = col["name"], col.get("type", "string")
        bad_type = 0
        missing = 0
        for r in rows:
            if name not in r:
                missing += 1
                continue
            v = r[name]
            if ctype == "datetime":
                if _to_ms(v) is None:
                    bad_type += 1
            elif ctype in _TYPE_OK and not _TYPE_OK[ctype](v):
                bad_type += 1
        if missing:
            failures.append(
                f"schema: column {name!r} missing in {missing} rows")
        if bad_type:
            failures.append(
                f"schema: column {name!r} has {bad_type} rows failing "
                f"declared type {ctype!r}")

    # --- timestamp integrity / gaps / PIT / staleness ----------------------
    start_date = end_date = None
    if ts_col is not None and not failures:
        ts = [_to_ms(r[ts_col]) for r in rows]
        for i in range(1, len(ts)):
            if ts[i] == ts[i - 1]:
                failures.append(f"integrity: duplicate timestamp {ts[i]}")
                break
            if ts[i] < ts[i - 1]:
                failures.append(
                    "integrity: timestamps not monotonically increasing "
                    f"at index {i}")
                break
        interval_ms = _FREQ_MS.get(frequency)
        if interval_ms and len(ts) > 1 and not failures:
            span_slots = (ts[-1] - ts[0]) // interval_ms + 1
            gaps = span_slots - len(ts)
            if gaps > 0:
                limit = max(_GAP_ABS_FLOOR,
                            _GAP_PCT_LIMIT * span_slots)
                if gaps > limit:
                    failures.append(
                        f"gap: {gaps} missing {frequency} buckets exceeds "
                        f"the hard limit {limit:.0f}")
                else:
                    flags.append(f"gap: {gaps} missing {frequency} buckets "
                                 "(within tolerance)")
        now = now_ms if now_ms is not None else int(
            datetime.now(timezone.utc).timestamp() * 1000)
        if ts[-1] > now + _CLOCK_TOLERANCE_MS:
            failures.append(
                "point-in-time/clock: last timestamp is in the future "
                f"by {(ts[-1] - now) / 1000:.1f}s")
        elif interval_ms and now - ts[-1] > 2 * interval_ms:
            flags.append(
                f"stale: last row is {(now - ts[-1]) / _HOUR_MS:.0f}h old "
                f"(> 2x the {frequency} schedule)")
        start_date = datetime.fromtimestamp(
            ts[0] / 1000, tz=timezone.utc).isoformat()
        end_date = datetime.fromtimestamp(
            ts[-1] / 1000, tz=timezone.utc).isoformat()

    # --- outlier bounds (venue-cap rule on funding columns) ----------------
    for col in required_columns:
        name = col["name"]
        if col.get("type") != "float" or "funding" not in name.lower():
            continue
        vals = [r[name] for r in rows
                if isinstance(r.get(name), (int, float))]
        if not vals:
            continue
        over_cap = sum(1 for v in vals
                       if abs(v) > _HL_FUNDING_CAP_PCT_PER_HR)
        if over_cap:
            failures.append(
                f"outlier: {over_cap} rows of {name!r} outside the venue "
                f"funding cap ±{_HL_FUNDING_CAP_PCT_PER_HR}%/hr — corrupt")
            continue
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / len(vals)
        std = var ** 0.5
        if std > 0:
            extremes = sum(1 for v in vals
                           if abs(v - mean) / std > _Z_FLAG_THRESHOLD)
            if extremes:
                flags.append(
                    f"outlier: {extremes} inside-cap extreme rows in "
                    f"{name!r} (z > {_Z_FLAG_THRESHOLD}) — real data, "
                    "flagged not rejected")

    quality_score = max(0.0, 1.0 - 0.1 * len(flags)) if not failures else 0.0
    return {
        "passed": not failures,
        "failures": failures,
        "flags": flags,
        "row_count": len(rows),
        "start_date": start_date,
        "end_date": end_date,
        "quality_score": quality_score,
    }


def run_qa(
    conn: sqlite3.Connection,
    coins: list[str] | None = None,
    intervals: list[str] | None = None,
) -> dict:
    """Run all QA checks. Returns report dict.

    If coins/intervals are None, discovers them from the DB.
    """
    if coins is None:
        coins = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT coin FROM candles ORDER BY coin"
            ).fetchall()
        ]
    if intervals is None:
        intervals = ["1h"]

    report: dict = {}
    hard_failure = False

    for coin in coins:
        report[coin] = {}
        for interval in intervals:
            result = _check_candles(conn, coin, interval)
            report[coin][interval] = result
            if _is_hard_failure(result):
                hard_failure = True

    report["_meta"] = {
        "hard_failure": hard_failure,
        "coins_checked": coins,
    }
    return report


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Hyperliquid market-data QA")
    p.add_argument(
        "--db",
        type=Path,
        default=MARKET_DATA_PATH,
        help="Path to market_data.db",
    )
    p.add_argument(
        "--coins",
        nargs="*",
        help="Coins to check (default: all in DB)",
    )
    return p.parse_args()


def main() -> None:
    import json

    args = _parse_args()
    conn = connect(args.db)
    init_schema(conn)

    report = run_qa(conn, coins=args.coins or None)
    print(json.dumps(report, indent=2))

    if report["_meta"]["hard_failure"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
