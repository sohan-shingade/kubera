"""Download historical funding rates from multiple CEX venues into the
shared kubera/data/flint.duckdb store. Unlocks the cross-venue funding
spread research area (firm/research_agenda.md item #1).

Each venue's snapshot lands in the venue_funding_rates table tagged with
its venue string ('binance', 'okx', 'bybit', 'hyperliquid'). Researcher
strategies read via `ctx.get_funding_by_venue(market, lookback)` which
returns {venue: [(ts, rate), ...]}.

Defaults: BTC-PERP, ETH-PERP, SOL-PERP across hyperliquid + binance + okx + bybit
from 2023-11-01 → today. Override via CLI args:
  python download_funding_multi_venue.py BTC-PERP ETH-PERP SOL-PERP --venues binance okx

Caveats:
- Binance: geo-blocks some regions (US — HTTP 451). Script logs and continues.
- OKX: rate limits (~20 req/min); built-in retry.
- Bybit: rate limits, paginated; some perp symbols differ from CEX naming.
- Hyperliquid is already covered by download_funding_hyperliquid.py;
  this script will skip it unless --include-hyperliquid is passed.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "flint.duckdb"

START_DATE = "2023-11-01"
DEFAULT_MARKETS = ["BTC-PERP", "ETH-PERP", "SOL-PERP"]
# Venues to fetch from. 'hyperliquid' is opt-in here because there's a
# dedicated script for it; the multi-venue script's value is the ALT venues.
DEFAULT_VENUES = ["binance", "okx", "bybit"]


def _provider_for(venue: str):
    """Return a Flint funding provider instance for the given venue."""
    from flint.providers.funding_rates import (
        BinanceFundingProvider,
        OKXFundingProvider,
        BybitFundingProvider,
        HyperliquidFundingProvider,
        GateioFundingProvider,
        BitgetFundingProvider,
    )
    return {
        "binance": BinanceFundingProvider,
        "okx": OKXFundingProvider,
        "bybit": BybitFundingProvider,
        "hyperliquid": HyperliquidFundingProvider,
        "gateio": GateioFundingProvider,
        "bitget": BitgetFundingProvider,
    }[venue]()


def _download_one(venue: str, market: str, start_ts: int, end_ts: int, store) -> int:
    """Fetch funding for (venue, market) and upsert. Returns rows written."""
    print(f"\n  [{venue}] {market}:")
    try:
        provider = _provider_for(venue)
    except KeyError:
        print(f"    unknown venue {venue!r}")
        return 0
    t0 = time.time()
    try:
        snaps = provider.fetch_funding(market, start_ts, end_ts)
    except Exception as e:
        print(f"    FETCH FAILED: {type(e).__name__}: {e}")
        provider.close()
        return 0
    finally:
        try: provider.close()
        except Exception: pass
    elapsed = time.time() - t0
    if not snaps:
        print(f"    {len(snaps)} rows in {elapsed:.1f}s — venue may not list this market or may have geo-blocked")
        return 0
    n = store.upsert_venue_funding(snaps)
    first = datetime.fromtimestamp(snaps[0].ts, tz=timezone.utc)
    last  = datetime.fromtimestamp(snaps[-1].ts, tz=timezone.utc)
    print(f"    {len(snaps):,} fetched ({first:%Y-%m-%d} → {last:%Y-%m-%d}), upserted {n:,} in {elapsed:.1f}s")
    return n


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("markets", nargs="*", default=DEFAULT_MARKETS)
    p.add_argument("--venues", nargs="+", default=DEFAULT_VENUES)
    p.add_argument("--include-hyperliquid", action="store_true",
                    help="Also fetch HL (already covered by download_funding_hyperliquid.py).")
    p.add_argument("--start", default=START_DATE)
    args = p.parse_args()

    venues = list(args.venues)
    if args.include_hyperliquid and "hyperliquid" not in venues:
        venues.append("hyperliquid")

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    from flint.store import FlintStore
    start_ts = int(datetime.strptime(args.start, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    end_ts = int(datetime.now(tz=timezone.utc).timestamp())

    print(f"Multi-venue funding download")
    print(f"  Markets:  {args.markets}")
    print(f"  Venues:   {venues}")
    print(f"  Range:    {args.start} → {datetime.fromtimestamp(end_ts, tz=timezone.utc):%Y-%m-%d}")
    print(f"  Target:   {DB_PATH} (table: venue_funding_rates)")

    store = FlintStore(str(DB_PATH))
    totals: dict[tuple[str, str], int] = {}
    try:
        for venue in venues:
            print(f"\n=== {venue} ===")
            for market in args.markets:
                totals[(venue, market)] = _download_one(venue, market, start_ts, end_ts, store)
    finally:
        store.close()

    # Final verification
    store = FlintStore(str(DB_PATH))
    try:
        print("\nFinal coverage in venue_funding_rates:")
        for venue in venues:
            for market in args.markets:
                rows = store.query_venue_funding(venue, market)
                if rows:
                    rates = [r["rate_hourly"] for r in rows]
                    span = (datetime.fromtimestamp(rows[0]["ts"], tz=timezone.utc).date(),
                            datetime.fromtimestamp(rows[-1]["ts"], tz=timezone.utc).date())
                    print(f"  {venue:12s} {market:10s} {len(rows):>7,} rows  ({span[0]} → {span[1]})  "
                          f"hourly-rate range [{min(rates):+.6f}, {max(rates):+.6f}]")
                else:
                    print(f"  {venue:12s} {market:10s} (no data — venue lacks the market or fetch failed)")
    finally:
        store.close()


if __name__ == "__main__":
    main()
