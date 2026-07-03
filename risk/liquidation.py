"""risk.liquidation — liquidation-distance monitor (board #25).

KUBERA_V2_DESIGN.md §2 Layer 2 requires a liquidation-distance check on
every fill/price event; #10 found no implementation existed. House style
matches risk/liveness.py: pure functions, injected inputs/now — no I/O
except the explicit market-data-store ATR reader.

Liquidation-price formula (isolated margin), verified against Hyperliquid's
published spec — docs.hyperliquid.xyz "Liquidations"
(https://hyperliquid.gitbook.io/hyperliquid-docs/trading/liquidations):

    liq_price = price - side * margin_available / position_size / (1 - l*side)
      side = 1 long, -1 short; position_size in coins (absolute)
      l    = 1 / MAINTENANCE_LEVERAGE, where maintenance leverage is 2x the
             market's max leverage — i.e. the maintenance margin is HALF the
             initial margin at max leverage (the §2 Margin Model rule, audit
             C6).
      margin_available (isolated) = isolated_margin
                                    - maintenance_margin_required
      maintenance_margin_required = l * position_size * price

The hyperliquid-python-sdk does NOT compute this — it only relays the
venue's `liquidationPx` inside user_state (hyperliquid/info.py). Computing
it deterministically here keeps the monitor venue-round-trip-free; the
venue's liquidationPx remains available as an operator cross-check.
Correctness identity (proven in tests/test_risk_liquidation.py, both
sides): at the returned price, remaining isolated equity exactly equals the
maintenance margin requirement — the definition of the liquidation
threshold.

check_liquidation_distance() flags any position whose mark is within
`atr_multiple` (default 3, per §2 L2) times the 24h ATR of its liquidation
price, action='reduce_50pct'. A mark at/past the liq price (distance <= 0)
always breaches. ATR comes from the existing market-data store
(datax/store.py candles, 1h interval): simple mean of the trailing 24 true
ranges — TR = max(high-low, |high-prev_close|, |low-prev_close|).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Callable, Optional

# §2 Layer 2: breach when liq distance < 3x 24h ATR.
DEFAULT_ATR_MULTIPLE = 3.0

# HL: maintenance leverage = 2 * max leverage (maintenance margin is half
# the initial margin at max leverage).
_MAINT_LEVERAGE_FACTOR = 2.0

ACTION = "reduce_50pct"

_ATR_BARS = 24  # 24h of 1h candles


def liquidation_price(
    *,
    entry_price: float,
    position_size: float,
    isolated_margin: float,
    max_leverage: float,
) -> float:
    """Deterministic isolated-margin liquidation price (formula + source in
    the module docstring). `position_size` is signed (long +, short -)."""
    if position_size == 0:
        raise ValueError("liquidation_price: position_size must be nonzero")
    if max_leverage <= 0:
        raise ValueError("liquidation_price: max_leverage must be positive")
    l = 1.0 / (_MAINT_LEVERAGE_FACTOR * max_leverage)
    side = 1.0 if position_size > 0 else -1.0
    size = abs(position_size)
    maintenance_required = l * size * entry_price
    margin_available = isolated_margin - maintenance_required
    return entry_price - side * margin_available / size / (1.0 - l * side)


def atr_24h(
    conn: sqlite3.Connection,
    market: str,
    *,
    interval: str = "1h",
    now: Optional[datetime] = None,
) -> Optional[float]:
    """24h ATR from the market-data store (datax candles schema): simple
    mean of the trailing `_ATR_BARS` true ranges at `interval`, using bars
    at/before `now` (all bars when now is None). Returns None when fewer
    than 2 bars exist — an honest "cannot compute", never a fabricated 0.

    `conn` is a caller-owned connection to the market-data store (tests pass
    a temp store; production callers open firm/market_data.db read-only).
    """
    sql = ("SELECT high, low, close FROM candles "
           "WHERE coin = ? AND interval = ?")
    params: list = [market, interval]
    if now is not None:
        sql += " AND t_open <= ?"
        params.append(int(now.timestamp() * 1000))
    sql += " ORDER BY t_open DESC LIMIT ?"
    params.append(_ATR_BARS + 1)  # need one prior close for the first TR
    rows = conn.execute(sql, params).fetchall()[::-1]  # oldest -> newest
    if len(rows) < 2:
        return None
    true_ranges = [
        max(
            float(cur[0]) - float(cur[1]),
            abs(float(cur[0]) - float(prev[2])),
            abs(float(cur[1]) - float(prev[2])),
        )
        for prev, cur in zip(rows, rows[1:])
    ]
    return sum(true_ranges) / len(true_ranges)


def check_liquidation_distance(
    positions: list[dict],
    *,
    price_lookup: Callable[[str], float],
    atr_lookup: Callable[[str], Optional[float]],
    atr_multiple: float = DEFAULT_ATR_MULTIPLE,
) -> list[dict]:
    """§2 L2 check. `positions` are injected isolated positions, one dict
    per position: {strategy_id?, market, position_size (signed coins),
    entry_price, isolated_margin, max_leverage}.

    Breach when distance-to-liquidation (mark to liq price, in the losing
    direction) < atr_multiple * 24h ATR — including distance <= 0 (mark
    at/past liq). Returns one breach dict per offending position with
    action='reduce_50pct'. A position whose ATR is unavailable is skipped
    (feed staleness is the stale-price breaker's job, not this monitor's).
    """
    breaches: list[dict] = []
    for pos in positions:
        size = float(pos["position_size"])
        if size == 0.0:
            continue
        market = pos["market"]
        atr = atr_lookup(market)
        if atr is None or atr <= 0:
            continue
        mark = float(price_lookup(market))
        liq = liquidation_price(
            entry_price=float(pos["entry_price"]),
            position_size=size,
            isolated_margin=float(pos["isolated_margin"]),
            max_leverage=float(pos["max_leverage"]),
        )
        # Distance in the losing direction: down for longs, up for shorts.
        distance = (mark - liq) if size > 0 else (liq - mark)
        floor = atr_multiple * float(atr)
        if distance < floor:
            breaches.append({
                "strategy_id": pos.get("strategy_id"),
                "market": market,
                "position_size": size,
                "mark_price": mark,
                "liq_price": liq,
                "distance_usd": distance,
                "atr_24h": float(atr),
                "floor_usd": floor,
                "action": ACTION,
            })
    return breaches
