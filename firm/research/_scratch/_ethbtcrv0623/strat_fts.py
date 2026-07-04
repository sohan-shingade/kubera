"""Funding term-structure fade (single market).

Not the level of funding (classic z-fade) but its TERM STRUCTURE: the deviation
of short-window mean funding from long-window mean funding. When short-window
funding accelerates well above its long-window base (longs crowding in and paying
up faster than the steady-state), price tends to revert DOWN over the next bars;
fade it (short). Symmetric on the short-crowding side. Single-leg, hysteresis."""

from collections import deque
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingTermStructureFade(Strategy):
    """Fade the short-vs-long funding slope, single market."""

    def __init__(self, short_win: int = 24, long_win: int = 168,
                 std_win: int = 336, entry: float = 1.0, exit: float = 0.3,
                 capital_frac: float = 0.95):
        self.short_win = short_win
        self.long_win = long_win
        self.std_win = std_win
        self.entry = entry
        self.exit = exit
        self.capital_frac = capital_frac
        self._slopes: deque = deque(maxlen=std_win)
        self._target = 0

    @property
    def name(self) -> str:
        return f"FundingTermStructureFade(s{self.short_win}h,l{self.long_win}h,e{self.entry})"

    def reset(self) -> None:
        self._slopes = deque(maxlen=self.std_win)
        self._target = 0

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        fr = ctx.get_funding_rates(candle.market, lookback=self.long_win)
        if len(fr) < self.long_win:
            return Signal.HOLD
        rates = np.asarray([r for _, r in fr], dtype=float)
        short_mean = float(rates[-self.short_win:].mean())
        long_mean = float(rates.mean())
        slope = short_mean - long_mean
        self._slopes.append(slope)
        if len(self._slopes) < self.std_win:
            return Signal.HOLD

        sd = float(np.std(self._slopes))
        if sd <= 1e-15:
            return Signal.HOLD
        z = slope / sd

        prev = self._target
        if z >= self.entry:
            self._target = -1           # funding accelerating up -> fade -> short
        elif z <= -self.entry:
            self._target = 1
        if abs(z) <= self.exit:
            self._target = 0

        if self._target == prev:
            return Signal.HOLD

        for pos in ctx.positions:
            if pos.market == candle.market:
                ctx.close_position(candle.market)
                break
        if self._target != 0:
            size = (float(ctx.account.equity) * self.capital_frac) / float(candle.close)
            if size > 0:
                side = Side.LONG if self._target == 1 else Side.SHORT
                ctx.market_order(candle.market, side, size)
        return Signal.HOLD
