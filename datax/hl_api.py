"""datax.hl_api — thin Hyperliquid /info client.

All network calls go through info(). Other functions are pure transformations
on top of info() — easy to monkeypatch in tests.

Rate limits: 1200 weight/min/IP.
  candleSnapshot: weight 60+  → sleep 300-500ms between calls
  default info:   weight 20   → sleep 300ms between calls
Exponential backoff on 429.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

_HL_URL = "https://api.hyperliquid.xyz/info"
_SLEEP_BETWEEN_CALLS = 0.35  # seconds — stays well under rate limit
_MAX_RETRIES = 5


def info(payload: dict) -> Any:
    """POST payload to HL /info, return parsed JSON.

    Retries with exponential backoff on HTTP 429.
    Uses stdlib urllib — no extra deps.
    """
    body = json.dumps(payload).encode()
    delay = 1.0
    for attempt in range(_MAX_RETRIES):
        req = urllib.request.Request(
            _HL_URL,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            raise
    raise RuntimeError(f"HL API: exhausted {_MAX_RETRIES} retries")


def top_perps(n: int = 50) -> list[str]:
    """Return the top-N perp coins by 24h notional volume, excluding delisted.

    Uses metaAndAssetCtxs: response is [meta, [ctx, ...]] where meta.universe
    and ctx list are aligned by index.
    """
    resp = info({"type": "metaAndAssetCtxs"})
    meta, ctxs = resp[0], resp[1]
    universe = meta["universe"]

    ranked: list[tuple[float, str]] = []
    for coin_meta, ctx in zip(universe, ctxs):
        name = coin_meta["name"]
        vol = float(ctx.get("dayNtlVlm", 0) or 0)
        if vol > 0:
            ranked.append((vol, name))

    ranked.sort(reverse=True)
    return [name for _, name in ranked[:n]]


def candle_snapshot(
    coin: str,
    interval: str,
    start_ms: int,
    end_ms: int,
) -> list[dict]:
    """Fetch all candles for coin/interval in [start_ms, end_ms).

    Paginates by advancing startTime past the last returned candle's t.
    Converts string OHLCV fields to float.
    Returns list of dicts with keys:
      coin, interval, t_open, open, high, low, close, volume, trade_count
    """
    results: dict[int, dict] = {}  # keyed by t_open for dedup
    cursor = start_ms

    while True:
        page = info(
            {
                "type": "candleSnapshot",
                "req": {
                    "coin": coin,
                    "interval": interval,
                    "startTime": cursor,
                    "endTime": end_ms,
                },
            }
        )
        time.sleep(_SLEEP_BETWEEN_CALLS)

        if not page:
            break

        for raw in page:
            t_open = int(raw["t"])
            results[t_open] = {
                "coin": coin,
                "interval": interval,
                "t_open": t_open,
                "open": float(raw["o"]),
                "high": float(raw["h"]),
                "low": float(raw["l"]),
                "close": float(raw["c"]),
                "volume": float(raw["v"]),
                "trade_count": int(raw["n"]),
            }

        # Advance cursor past the last candle's t_open
        last_t = int(page[-1]["t"])
        next_cursor = last_t + 1  # +1ms to avoid re-fetching
        if next_cursor <= cursor:
            # No progress — avoid infinite loop
            break
        cursor = next_cursor

        # If the last returned candle is already at or past end_ms, stop
        if last_t >= end_ms:
            break

    return sorted(results.values(), key=lambda r: r["t_open"])


def funding_history(
    coin: str,
    start_ms: int,
    end_ms: int,
) -> list[dict]:
    """Fetch funding history for coin in [start_ms, end_ms).

    Paginates by advancing startTime past the last returned record's time.
    Returns list of dicts: coin, time, funding_rate (float), premium (float).
    """
    results: dict[int, dict] = {}
    cursor = start_ms

    while True:
        page = info(
            {
                "type": "fundingHistory",
                "coin": coin,
                "startTime": cursor,
                "endTime": end_ms,
            }
        )
        time.sleep(_SLEEP_BETWEEN_CALLS)

        if not page:
            break

        for raw in page:
            t = int(raw["time"])
            results[t] = {
                "coin": coin,
                "time": t,
                "funding_rate": float(raw["fundingRate"]),
                "premium": float(raw["premium"]),
            }

        last_t = int(page[-1]["time"])
        next_cursor = last_t + 1
        if next_cursor <= cursor:
            break
        cursor = next_cursor

        if last_t >= end_ms:
            break

    return sorted(results.values(), key=lambda r: r["time"])
