"""Download PERP candles from Pyth Benchmarks into kubera/data/flint.duckdb.

Defaults: SOL-PERP, BTC-PERP, ETH-PERP from 2023-11-01 → today.
Override markets via CLI args: `python download_sol_perp_pyth.py SOL-PERP DOGE-PERP`.

Pyth's TradingView-shim caps each response at 365 days, so we chunk.
Idempotent — re-running upserts the same rows.

Why Pyth: canonical price oracle for SOL/BTC/ETH/etc. with history back to 2023+
at any standard resolution. Hyperliquid's public REST API only retains ~7 months
of hourly history. Funding rates come from the venue-specific provider (see
download_funding_hyperliquid.py).
"""
from __future__ import annotations

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "flint.duckdb"

START_DATE = "2023-11-01"
DEFAULT_MARKETS = ["SOL-PERP", "BTC-PERP", "ETH-PERP"]
CHUNK_DAYS = 365  # Pyth Benchmarks API cap


def _chunk_ranges(start_ts: int, end_ts: int, chunk_s: int):
    cur = start_ts
    while cur < end_ts:
        yield cur, min(cur + chunk_s, end_ts)
        cur += chunk_s


def _download_resolution(provider, store, market: str, resolution_s: int, label: str,
                         start_ts: int, end_ts: int) -> int:
    print(f"\n  [{market}] {label}:")
    total = 0
    for c_start, c_end in _chunk_ranges(start_ts, end_ts, CHUNK_DAYS * 86400):
        candles = provider.fetch_candles(market, resolution_s, c_start, c_end)
        n = store.upsert_candles(candles) if candles else 0
        total += n
        print(f"    {datetime.fromtimestamp(c_start, tz=timezone.utc):%Y-%m-%d} → "
              f"{datetime.fromtimestamp(c_end, tz=timezone.utc):%Y-%m-%d}: "
              f"{len(candles):,} fetched, {n:,} upserted")
        time.sleep(0.2)
    return total


def main() -> None:
    markets = sys.argv[1:] if len(sys.argv) > 1 else DEFAULT_MARKETS

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    from flint.store import FlintStore
    from flint.providers.pyth_candles import PythCandleProvider

    start_ts = int(datetime.strptime(START_DATE, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    end_ts = int(datetime.now(tz=timezone.utc).timestamp())

    print(f"Downloading {len(markets)} market(s) from Pyth: {markets}")
    print(f"  Range: {START_DATE} → {datetime.fromtimestamp(end_ts, tz=timezone.utc):%Y-%m-%d}")
    print(f"  Target: {DB_PATH}")

    provider = PythCandleProvider()
    store = FlintStore(str(DB_PATH))
    t0 = time.time()
    try:
        for market in markets:
            print(f"\n=== {market} ===")
            _download_resolution(provider, store, market, 3600, "Hourly (3600s)", start_ts, end_ts)
            _download_resolution(provider, store, market, 86400, "Daily  (86400s)", start_ts, end_ts)
    finally:
        provider.close()
        store.close()
    elapsed = time.time() - t0

    # Verify final state per-market
    store = FlintStore(str(DB_PATH))
    try:
        print(f"\nDone in {elapsed:.1f}s")
        print(f"Final state of {DB_PATH}:")
        for market in markets:
            h = store.query_candles(market, 3600)
            d = store.query_candles(market, 86400)
            if h:
                print(f"  {market} @ 1h: {len(h):,} candles  "
                      f"({datetime.fromtimestamp(h[0].ts, tz=timezone.utc):%Y-%m-%d} → "
                      f"{datetime.fromtimestamp(h[-1].ts, tz=timezone.utc):%Y-%m-%d})")
            else:
                print(f"  {market} @ 1h: 0 candles (NO DATA)")
            if d:
                print(f"  {market} @ 1d: {len(d):,} candles  "
                      f"({datetime.fromtimestamp(d[0].ts, tz=timezone.utc):%Y-%m-%d} → "
                      f"{datetime.fromtimestamp(d[-1].ts, tz=timezone.utc):%Y-%m-%d})")
    finally:
        store.close()


if __name__ == "__main__":
    main()
