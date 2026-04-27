"""Sanity baseline: classic funding carry (long when funding negative) daily."""
from __future__ import annotations
from typing import List, Optional
from flint.models import Candle, Side, Signal
from flint.strategy.base import Strategy


class FundingCarrySanity(Strategy):
    def __init__(self, threshold: float = 0.00002, hold_days: int = 7, position_fraction: float = 0.5):
        self.threshold = float(threshold)
        self.hold_days = int(hold_days)
        self.position_fraction = float(position_fraction)
        self._bars_in_position = 0

    @property
    def name(self) -> str:
        return f"FundingCarrySanity(thr={self.threshold},hold={self.hold_days}d)"

    def reset(self) -> None:
        self._bars_in_position = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None: return Signal.HOLD
        pos = ctx.position(candle.market) if hasattr(ctx, "position") else None
        if pos is not None:
            self._bars_in_position += 1
            if self._bars_in_position >= self.hold_days:
                ctx.close_position(candle.market)
                self._bars_in_position = 0
            return Signal.HOLD
        rates = ctx.get_funding_rates(candle.market, lookback=24)
        if not rates or len(rates) < 8:
            return Signal.HOLD
        # avg of last 24 hourly rates
        avg = sum(r for _, r in rates) / len(rates)
        if abs(avg) < self.threshold:
            return Signal.HOLD
        # Take the side that COLLECTS funding: short if positive, long if negative
        side = Side.SHORT if avg > 0 else Side.LONG
        cash = float(ctx.account.cash)
        size = (cash * self.position_fraction) / float(candle.close)
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(candle.market, side, size, tag="carry")
        self._bars_in_position = 1
        return Signal.HOLD
