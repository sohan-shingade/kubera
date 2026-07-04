"""CLV dip-buy gated by a trailing-SMA trend regime (long-only, no shorts).

Hypothesis: buying a low-close-location-value day (forced-seller overshoot of
the session low; passive DCA + HL HLP refill the book) only pays when the market
is in a risk-on uptrend. Without the gate the trade is unhedged beta that
inverts in a downtrend. Gate = current close above its trailing N-hour SMA.
Enter LONG on a low-CLV day IF the gate is on; exit on a high-CLV day OR when
the gate turns off (close falls below SMA). Daily CLV bucketing, hourly SMA
from the candle history the bridge supplies; decision on the first bar of a new
UTC day from the completed prior day (no look-ahead).
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal

_DAY_S = 86400


class GatedClvDipBuy(Strategy):
    """Long a low-CLV day only while close > trailing SMA(sma_h); exit high-CLV or gate-off."""

    def __init__(self, enter: float = 0.25, exit: float = 0.75, sma_h: int = 168):
        self.enter = enter
        self.exit = exit
        self.sma_h = sma_h
        self.reset()

    @property
    def name(self) -> str:
        return f"GatedClvDipBuy(en{self.enter},ex{self.exit},sma{self.sma_h}h)"

    def reset(self) -> None:
        self._cur_day: Optional[int] = None
        self._h: float = 0.0
        self._l: float = 0.0
        self._c: float = 0.0
        self._state: int = 0

    def _gate_on(self, candle: Candle, history: List[Candle]) -> bool:
        if len(history) < self.sma_h:
            return False
        closes = [c.close for c in history[-self.sma_h:]]
        sma = sum(closes) / len(closes)
        return candle.close > sma

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        day = int(candle.ts // _DAY_S)

        if self._cur_day is None:
            self._cur_day = day
            self._h, self._l, self._c = candle.high, candle.low, candle.close
            return Signal.HOLD

        if day == self._cur_day:
            if candle.high > self._h:
                self._h = candle.high
            if candle.low < self._l:
                self._l = candle.low
            self._c = candle.close
            return Signal.HOLD

        rng = self._h - self._l
        clv = (self._c - self._l) / rng if rng > 0 else 0.5
        gate = self._gate_on(candle, history)

        sig = Signal.HOLD
        if self._state == 0:
            if clv < self.enter and gate:
                self._state = 1
                sig = Signal.BUY
        else:  # long
            if clv > self.exit or not gate:
                self._state = 0
                sig = Signal.SELL

        self._cur_day = day
        self._h, self._l, self._c = candle.high, candle.low, candle.close
        return sig
