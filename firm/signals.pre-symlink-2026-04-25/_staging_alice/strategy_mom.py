"""Sanity baseline: simple SOL momentum (24h log-return) on hourly bars."""
from __future__ import annotations
from typing import Dict, List, Optional
import math
import numpy as np
from flint.models import Candle, Side, Signal
from flint.strategy.base import Strategy


class SimpleMom(Strategy):
    def __init__(self, lookback: int = 24, threshold: float = 0.02, hold_hours: int = 24, position_fraction: float = 0.5):
        self.lookback = int(lookback)
        self.threshold = float(threshold)
        self.hold_hours = int(hold_hours)
        self.position_fraction = float(position_fraction)
        self._bars_in_position = 0

    @property
    def name(self) -> str:
        return f"SimpleMom(lb={self.lookback},thr={self.threshold},hold={self.hold_hours}h)"

    def reset(self) -> None:
        self._bars_in_position = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        pos = ctx.position(candle.market) if hasattr(ctx, "position") else None
        if pos is not None:
            self._bars_in_position += 1
            if self._bars_in_position >= self.hold_hours:
                ctx.close_position(candle.market)
                self._bars_in_position = 0
            return Signal.HOLD
        if len(history) < self.lookback + 1:
            return Signal.HOLD
        c0 = history[-(self.lookback + 1)].close
        c1 = candle.close
        if c0 <= 0 or c1 <= 0:
            return Signal.HOLD
        ret = math.log(c1 / c0)
        if abs(ret) < self.threshold:
            return Signal.HOLD
        side = Side.LONG if ret > 0 else Side.SHORT
        cash = float(ctx.account.cash)
        size = (cash * self.position_fraction) / float(candle.close)
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(candle.market, side, size, tag="mom")
        self._bars_in_position = 1
        return Signal.HOLD
