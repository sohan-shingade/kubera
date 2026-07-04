"""Dollar-neutral alt-panel cross-sectional liquidity tilt.

Within a 16-name alt-perp panel, rank names by their trailing-mean
Corwin-Schultz (2012) estimated effective bid-ask spread, computed from
2-day high-low ranges only (our venue candles are zero-volume, so a
high-low spread estimator is the only liquidity proxy available). Long the
narrowest-spread names (liquid majors), short the widest-spread names
(thin, retail-crowded lottery alts), equal-dollar, rebalanced weekly.

Mechanism: the perp is the retail leverage-long vehicle; the thin
wide-spread alts attract crowded lottery-seeking longs that pay persistent
funding and over-pay the illiquidity/inventory premium, so they are
structurally over-priced vs the liquid majors. Same perp-crowding story as
betting-against-beta, on the orthogonal liquidity axis. Daily OHLC is
aggregated in-strategy from the hourly feed so the construct is identical
under hourly re-runs. A one-name rank-membership hysteresis buffer keeps the
long/short book stable across near-tied spreads so the fill sequence is
reproducible process-to-process.
"""

from typing import Dict, List, Optional, Tuple

import math

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltLiquiditySpreadTilt(Strategy):
    """Long bottom-K / short top-K alt perps by trailing Corwin-Schultz spread."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "BONK-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "JUP-PERP",
        "LINK-PERP",
        "OP-PERP",
        "PYTH-PERP",
        "RENDER-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "WIF-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        spread_window_days: int = 60,
        rebalance_hours: int = 168,
        n_legs: int = 4,
        gross_frac: float = 0.40,
    ):
        self.spread_window_days = spread_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltLiquiditySpreadTilt(w{self.spread_window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_ohlc(self, candles: List[Candle]) -> Dict[int, Tuple[float, float]]:
        """Map UTC day index -> (high, low) of that day from hourly bars."""
        hi: Dict[int, float] = {}
        lo: Dict[int, float] = {}
        for c in candles:
            d = c.ts // 86400
            if d not in hi:
                hi[d] = c.high
                lo[d] = c.low
            else:
                if c.high > hi[d]:
                    hi[d] = c.high
                if c.low < lo[d]:
                    lo[d] = c.low
        return {d: (hi[d], lo[d]) for d in hi}

    @staticmethod
    def _cs_spread(h1: float, l1: float, h2: float, l2: float) -> float:
        """Corwin-Schultz (2012) effective spread from two consecutive days.

        Day 1 = (h1, l1), day 2 = (h2, l2). Returns the spread estimate S
        (>= 0; negatives are floored to 0 per the original paper)."""
        if l1 <= 0 or l2 <= 0:
            return 0.0
        b = math.log(h1 / l1) ** 2 + math.log(h2 / l2) ** 2
        hh = h1 if h1 > h2 else h2
        ll = l1 if l1 < l2 else l2
        if ll <= 0:
            return 0.0
        g = math.log(hh / ll) ** 2
        denom = 3.0 - 2.0 * math.sqrt(2.0)
        alpha = (math.sqrt(2.0 * b) - math.sqrt(b)) / denom - math.sqrt(g / denom)
        s = 2.0 * (math.exp(alpha) - 1.0) / (1.0 + math.exp(alpha))
        return s if s > 0.0 else 0.0

    def _panel_spreads(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Trailing-mean Corwin-Schultz spread for each available name over a
        fixed calendar-day grid ending at the last completed UTC day. Names
        missing any day on the grid are skipped. None if breadth < MIN_NAMES."""
        need_days = self.spread_window_days + 1  # day-pairs -> window spreads
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        spreads: Dict[str, float] = {}
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            doh = self._daily_ohlc(candles)
            if any(d not in doh for d in grid):
                continue
            vals = []
            ok = True
            for i in range(1, len(grid)):
                h1, l1 = doh[grid[i - 1]]
                h2, l2 = doh[grid[i]]
                if h1 <= 0 or l1 <= 0 or h2 <= 0 or l2 <= 0:
                    ok = False
                    break
                vals.append(self._cs_spread(h1, l1, h2, l2))
            if not ok or not vals:
                continue
            spreads[m] = float(np.mean(vals))

        if len(spreads) < self.MIN_NAMES:
            return None
        return spreads

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        if (
            self._last_rebalance_ts is not None
            and ts - self._last_rebalance_ts < self.rebalance_hours * 3600
        ):
            return Signal.HOLD

        spreads = self._panel_spreads(ctx, current_day=ts // 86400)
        if spreads is None:
            return Signal.HOLD

        # Low spread = liquid = LONG; high spread = illiquid/crowded = SHORT.
        # Deterministic tie-break on market name so the rank is identical across
        # processes; a one-name rank-membership HYSTERESIS buffer keeps a held
        # name in its leg until it drifts past rank (n_legs + 1) from the edge,
        # which stops near-tied spreads from churning the book and makes the
        # fill sequence reproducible process-to-process.
        ranked = sorted(spreads, key=lambda m: (spreads[m], m))
        n = self.n_legs
        keep = self.n_legs + 1  # one-name hysteresis buffer
        held_long = {p.market for p in ctx.positions if p.side == Side.LONG}
        held_short = {p.market for p in ctx.positions if p.side == Side.SHORT}
        long_band = set(ranked[:keep])
        short_band = set(ranked[-keep:])

        longs: List[str] = [m for m in ranked if m in held_long and m in long_band]
        for m in ranked:
            if len(longs) >= n:
                break
            if m not in longs and m not in held_short:
                longs.append(m)
        shorts: List[str] = [
            m for m in reversed(ranked) if m in held_short and m in short_band
        ]
        for m in reversed(ranked):
            if len(shorts) >= n:
                break
            if m not in shorts and m not in longs:
                shorts.append(m)
        long_set = set(longs[:n])
        short_set = set(shorts[:n])

        target_side = {}
        for m in long_set:
            target_side[m] = Side.LONG
        for m in short_set:
            target_side[m] = Side.SHORT

        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m, side in target_side.items():
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
