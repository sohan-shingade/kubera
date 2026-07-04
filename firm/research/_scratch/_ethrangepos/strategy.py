"""ETH range-position breakout continuation, deployed long/flat hysteresis.

Mechanism: when the daily close sits in the top of its trailing N-day high/low
range (Williams %R style range-position), price has pressed through trailing
resistance where the resting ask book is thin and short-covering plus CTA adds
extend the move. We go long when range-position crosses above `enter`, and step
flat only when it falls back below `exit` (mid-range). The hysteresis band leaves
the impatient-crowd pullback to us and rides the residual trend.

Long/flat only (maps to v1 Signal adapter: BUY opens long if flat, SELL flattens).
Decisions are made on UTC-daily bars aggregated internally from the hourly feed,
so the strategy is decision-stable whether the bridge runs hourly or daily.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class EthRangePosBreakoutCont(Strategy):
    """ETH daily range-position breakout continuation, long/flat hysteresis."""

    def __init__(self, lookback_days: int = 20, enter: float = 0.75, exit: float = 0.50):
        self.lookback_days = lookback_days
        self.enter = enter
        self.exit = exit
        self.reset()

    @property
    def name(self) -> str:
        return f"EthRangePosBreakoutCont(N{self.lookback_days}d,e{self.enter},x{self.exit})"

    def reset(self) -> None:
        # Completed UTC-daily bars (high, low, close).
        self._day_high: List[float] = []
        self._day_low: List[float] = []
        self._day_close: List[float] = []
        # In-progress day accumulator.
        self._cur_day: Optional[int] = None
        self._cur_high: float = 0.0
        self._cur_low: float = 0.0
        self._cur_close: float = 0.0
        # Position state for the hysteresis machine: 0 flat, 1 long.
        self._pos: int = 0

    def _finalize_day(self) -> None:
        if self._cur_day is None:
            return
        self._day_high.append(self._cur_high)
        self._day_low.append(self._cur_low)
        self._day_close.append(self._cur_close)
        # Keep memory bounded.
        if len(self._day_close) > self.lookback_days + 5:
            self._day_high = self._day_high[-(self.lookback_days + 5):]
            self._day_low = self._day_low[-(self.lookback_days + 5):]
            self._day_close = self._day_close[-(self.lookback_days + 5):]

    def _range_position(self) -> Optional[float]:
        N = self.lookback_days
        if len(self._day_close) < N:
            return None
        hi = max(self._day_high[-N:])
        lo = min(self._day_low[-N:])
        if hi <= lo:
            return None
        return (self._day_close[-1] - lo) / (hi - lo)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        day = candle.ts // 86400

        if self._cur_day is None:
            # First bar: start accumulating.
            self._cur_day = day
            self._cur_high = candle.high
            self._cur_low = candle.low
            self._cur_close = candle.close
            return Signal.HOLD

        if day == self._cur_day:
            # Same UTC day: update the in-progress bar, no new decision.
            if candle.high > self._cur_high:
                self._cur_high = candle.high
            if candle.low < self._cur_low:
                self._cur_low = candle.low
            self._cur_close = candle.close
            return Signal.HOLD

        # New UTC day rolled over -> the previous day is complete. Decide on it.
        self._finalize_day()
        # Start the new in-progress day with this bar.
        self._cur_day = day
        self._cur_high = candle.high
        self._cur_low = candle.low
        self._cur_close = candle.close

        rp = self._range_position()
        if rp is None:
            return Signal.HOLD

        prev = self._pos
        if self._pos == 0 and rp > self.enter:
            self._pos = 1
        elif self._pos == 1 and rp < self.exit:
            self._pos = 0

        if self._pos == 1 and prev == 0:
            return Signal.BUY
        if self._pos == 0 and prev == 1:
            return Signal.SELL
        return Signal.HOLD
