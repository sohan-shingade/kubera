"""datax.backfill — Hyperliquid market-data backfill runner.

CLI usage:
  python -m datax.backfill --candles --funding --coins 50 --days 365

Design:
- Idempotent: re-running skips nothing at DB level (upserts are cheap), but
  backfill_log records every successful run for audit.
- Per-coin progress lines to stdout.
- Candles: 1h interval, as far back as HL allows (~208 days max).
- Funding: hourly, up to --days back.
- Does NOT make real network calls in tests — callers monkeypatch hl_api.

DO NOT touch orchestrator/, scheduler.py, ledger.py, agent_runtime.py.
"""
from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from datax import hl_api
from datax.store import (
    MARKET_DATA_PATH,
    connect,
    init_schema,
    log_backfill,
    upsert_candles,
    upsert_funding,
)

logger = logging.getLogger(__name__)

_CANDLE_INTERVAL = "1h"
_HOUR_MS = 3_600_000
# HL only keeps ~208 days of 1h candles (5000 candles max)
_CANDLE_MAX_DAYS = 208


def run_backfill(
    conn: sqlite3.Connection,
    *,
    coins: list[str],
    do_candles: bool = True,
    do_funding: bool = True,
    candle_start_ms: int | None = None,
    candle_end_ms: int | None = None,
    funding_start_ms: int | None = None,
    funding_end_ms: int | None = None,
) -> None:
    """Core backfill logic.  Called by __main__ and directly by tests.

    All timestamps are milliseconds since epoch (UTC).
    """
    now_ms = int(datetime.now(tz=timezone.utc).timestamp() * 1000)

    if candle_end_ms is None:
        candle_end_ms = now_ms
    if candle_start_ms is None:
        candle_start_ms = candle_end_ms - _CANDLE_MAX_DAYS * 24 * _HOUR_MS

    if funding_end_ms is None:
        funding_end_ms = now_ms
    if funding_start_ms is None:
        funding_start_ms = funding_end_ms - 365 * 24 * _HOUR_MS

    for coin in coins:
        if do_candles:
            logger.info("candles %s %s → fetching …", coin, _CANDLE_INTERVAL)
            rows = hl_api.candle_snapshot(
                coin, _CANDLE_INTERVAL, candle_start_ms, candle_end_ms
            )
            upsert_candles(conn, rows)
            log_backfill(
                conn,
                source="hyperliquid",
                coin=coin,
                kind="candles",
                from_ts=candle_start_ms,
                to_ts=candle_end_ms,
                rows=len(rows),
            )
            print(
                f"[backfill] candles {coin}: {len(rows)} rows "
                f"({datetime.fromtimestamp(candle_start_ms/1000, tz=timezone.utc).date()} "
                f"→ {datetime.fromtimestamp(candle_end_ms/1000, tz=timezone.utc).date()})"
            )

        if do_funding:
            logger.info("funding %s → fetching …", coin)
            rows = hl_api.funding_history(coin, funding_start_ms, funding_end_ms)
            upsert_funding(conn, rows)
            log_backfill(
                conn,
                source="hyperliquid",
                coin=coin,
                kind="funding",
                from_ts=funding_start_ms,
                to_ts=funding_end_ms,
                rows=len(rows),
            )
            print(
                f"[backfill] funding {coin}: {len(rows)} rows "
                f"({datetime.fromtimestamp(funding_start_ms/1000, tz=timezone.utc).date()} "
                f"→ {datetime.fromtimestamp(funding_end_ms/1000, tz=timezone.utc).date()})"
            )


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Hyperliquid market-data backfill")
    p.add_argument("--candles", action="store_true", default=False)
    p.add_argument("--funding", action="store_true", default=False)
    p.add_argument(
        "--coins",
        type=int,
        default=50,
        metavar="N",
        help="Top-N perps by 24h volume (default 50)",
    )
    p.add_argument(
        "--days",
        type=int,
        default=365,
        metavar="DAYS",
        help="Days of funding history (default 365; candles capped at ~208 by HL)",
    )
    p.add_argument(
        "--db",
        type=Path,
        default=MARKET_DATA_PATH,
        help="Path to market_data.db (default: firm/market_data.db)",
    )
    return p.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = _parse_args()

    if not args.candles and not args.funding:
        print("Nothing to do — pass --candles and/or --funding")
        return

    conn = connect(args.db)
    init_schema(conn)

    print(f"[backfill] fetching top {args.coins} perps by 24h volume …")
    coins = hl_api.top_perps(n=args.coins)
    print(f"[backfill] coins: {coins}")

    now_ms = int(datetime.now(tz=timezone.utc).timestamp() * 1000)
    candle_days = min(args.days, _CANDLE_MAX_DAYS)
    run_backfill(
        conn,
        coins=coins,
        do_candles=args.candles,
        do_funding=args.funding,
        candle_start_ms=now_ms - candle_days * 24 * _HOUR_MS,
        candle_end_ms=now_ms,
        funding_start_ms=now_ms - args.days * 24 * _HOUR_MS,
        funding_end_ms=now_ms,
    )
    print("[backfill] done")


if __name__ == "__main__":
    main()
