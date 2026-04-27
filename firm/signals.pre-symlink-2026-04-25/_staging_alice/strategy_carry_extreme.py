"""Funding carry but only on large-magnitude funding (risk-on/off filter)."""
from __future__ import annotations
from typing import List, Optional
import numpy as np
from flint.models import Candle, Side, Signal
from flint.strategy.base import Strategy


class FundingCarryExtreme(Strategy):
    def __init__(self, mag_threshold: float = 0.00005, hold_days: int = 5, position_fraction: float = 0.5,
                 lookback_h: int = 48):
        self.mag_threshold = float(mag_threshold)
        self.hold_days = int(hold_days)
        self.position_fraction = float(position_fraction)
        self.lookback_h = int(lookback_h)
        self._bars_in_position = 0

    @property
    def name(self) -> str:
        return f"FundingCarryExtreme(thr={self.mag_threshold},hold={self.hold_days}d)"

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
        rates = ctx.get_funding_rates(candle.market, lookback=self.lookback_h)
        if not rates or len(rates) < self.lookback_h // 2:
            return Signal.HOLD
        rs = [r for _, r in rates]
        # Persistence requirement: avg AND median must be on the same side; magnitude > threshold
        avg = sum(rs) / len(rs)
        med = float(np.median(rs))
        if avg * med <= 0:
            return Signal.HOLD
        if abs(avg) < self.mag_threshold:
            return Signal.HOLD
        # Side that COLLECTS funding
        side = Side.SHORT if avg > 0 else Side.LONG
        cash = float(ctx.account.cash)
        size = (cash * self.position_fraction) / float(candle.close)
        if size <= 0: return Signal.HOLD
        ctx.market_order(candle.market, side, size, tag="carry_extreme")
        self._bars_in_position = 1
        return Signal.HOLD
