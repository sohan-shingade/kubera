"""Dollar-neutral alt-panel nearness-to-high (George-Hwang 52wk-high momentum).

Within a liquid alt-perp panel, rank names by nearness = close / max(high over the
trailing N-day window). Long the names nearest their high (top-K), short the names
farthest below their high (bottom-K), equal-dollar, rebalanced weekly. Traders anchor
to the salient recent high; names approaching it under-react (reluctance to bid past
the anchor) and drift up, while names far below stay anchored down. Daily highs are
aggregated in-strategy from the hourly feed so the construct is identical under hourly
re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltNearnessToHigh(Strategy):
    """Long top-K nearest-to-high / short bottom-K farthest, alt-perp panel."""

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
        window_days: int = 90,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.window_days = window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltNearnessToHigh(w{self.window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_highs(self, candles: List[Candle]) -> Dict[int, float]:
        """Map UTC day index -> max high of that day."""
        out: Dict[int, float] = {}
        for c in candles:
            d = c.ts // 86400
            h = c.high
            if d not in out or h > out[d]:
                out[d] = h
        return out

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _nearness(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """nearness = last close / max(daily high) over the trailing window for
        each available name. Fixed calendar-day grid ending at the last fully
        completed UTC day; names missing any grid day are skipped this rebalance.
        None if breadth < MIN_NAMES."""
        grid = list(range(current_day - self.window_days, current_day))
        lookback_hours = (self.window_days + 10) * 24

        out: Dict[str, float] = {}
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dh = self._daily_highs(candles)
            dc = self._daily_closes(candles)
            if any(d not in dh for d in grid):
                continue
            highs = [dh[d] for d in grid]
            hi = max(highs)
            last_close = dc[grid[-1]]
            if hi <= 0 or last_close <= 0:
                continue
            out[m] = last_close / hi
        if len(out) < self.MIN_NAMES:
            return None
        return out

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

        near = self._nearness(ctx, current_day=ts // 86400)
        if near is None:
            return Signal.HOLD

        ranked = sorted(near, key=near.get)  # ascending: farthest-from-high first
        shorts = set(ranked[: self.n_legs])
        longs = set(ranked[-self.n_legs :])

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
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
