"""Download historical funding rates from Hyperliquid into kubera/data/flint.duckdb.

Writes to the `venue_funding_rates` table, keyed on (venue, market, ts).
The bridge reads from this table when a backtest config passes
`include_funding=True` (see flint_bridge._load_funding_rates).

Defaults: SOL-PERP, BTC-PERP, ETH-PERP from 2023-11-01 → today.
Override markets via CLI args: `python download_funding_hyperliquid.py SOL-PERP DOGE-PERP`.
Hyperliquid returns up to ~2000 funding records per request, so the provider
paginates under the hood — no chunking needed here.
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


def _download_one(provider, store, market: str, start_ts: int, end_ts: int) -> int:
    print(f"\n=== {market} ===")
    t0 = time.time()
    snaps = provider.fetch_funding(market, start_ts, end_ts)
    elapsed = time.time() - t0
    print(f"  Fetched {len(snaps):,} funding records in {elapsed:.1f}s")

    if not snaps:
        print(f"  WARNING: Hyperliquid returned no funding records for {market}")
        return 0

    first = datetime.fromtimestamp(snaps[0].ts, tz=timezone.utc)
    last = datetime.fromtimestamp(snaps[-1].ts, tz=timezone.utc)
    print(f"  First: {first:%Y-%m-%d %H:%M}")
    print(f"  Last : {last:%Y-%m-%d %H:%M}")

    n = store.upsert_venue_funding(snaps)
    print(f"  Upserted {n:,} rows")
    return n


def main() -> None:
    markets = sys.argv[1:] if len(sys.argv) > 1 else DEFAULT_MARKETS

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    from flint.store import FlintStore
    from flint.providers.funding_rates import HyperliquidFundingProvider

    start_ts = int(datetime.strptime(START_DATE, "%Y-%m-%d")
                   .replace(tzinfo=timezone.utc).timestamp())
    end_ts = int(datetime.now(tz=timezone.utc).timestamp())

    print(f"Downloading {len(markets)} market(s) funding from Hyperliquid: {markets}")
    print(f"  Range: {START_DATE} → {datetime.fromtimestamp(end_ts, tz=timezone.utc):%Y-%m-%d}")
    print(f"  Target: {DB_PATH} (table: venue_funding_rates, venue='hyperliquid')")

    provider = HyperliquidFundingProvider()
    store = FlintStore(str(DB_PATH))
    totals: dict[str, int] = {}
    try:
        for market in markets:
            totals[market] = _download_one(provider, store, market, start_ts, end_ts)
    finally:
        provider.close()
        store.close()

    # Final verification
    store = FlintStore(str(DB_PATH))
    try:
        print("\nFinal state of venue_funding_rates (hyperliquid):")
        for market in markets:
            verified = store.query_venue_funding("hyperliquid", market)
            if verified:
                rates = [v["rate_hourly"] for v in verified]
                print(f"  {market}: {len(verified):,} rows — "
                      f"min {min(rates):+.6f}, max {max(rates):+.6f}, "
                      f"mean {sum(rates)/len(rates):+.6f}")
            else:
                print(f"  {market}: 0 rows (NO DATA)")
    finally:
        store.close()


if __name__ == "__main__":
    main()
