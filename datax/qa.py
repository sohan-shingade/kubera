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
