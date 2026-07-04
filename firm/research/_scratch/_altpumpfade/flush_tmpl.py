from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltFlushReversion(Strategy):
    """Long alt-perp flushes: fade large multi-hour down-moves, capture the bounce.

    Enter LONG after a <thr return over LB bars (a flush) while flat, hold H bars,
    then close. Re-arms on the next flush.
    """

    LB = __LB__               # lookback bars for the flush return
    FLUSH_THR = __THR__       # return over LB that defines a flush (negative)
    HOLD_H = __HOLD_H__       # bars to hold the long
    SIZE_FRAC = 0.95

    def __init__(self) -> None:
        self._entry_i: Optional[int] = None
        self._i = 0

    @property
    def name(self) -> str:
        return f"AltFlushReversion(lb={self.LB}h,thr={self.FLUSH_THR},H={self.HOLD_H})"

    def reset(self) -> None:
        self._entry_i = None
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        self._i += 1
        if ctx is None or len(history) < self.LB + 1:
            return Signal.HOLD

        have_pos = any(p.market == candle.market for p in ctx.positions)
        if have_pos:
            if self._entry_i is not None and (self._i - self._entry_i) >= self.HOLD_H:
                ctx.close_position(candle.market)
                self._entry_i = None
            return Signal.HOLD

        r = candle.close / history[-(self.LB + 1)].close - 1.0
        if r < self.FLUSH_THR:
            size = (ctx.account.cash * self.SIZE_FRAC) / candle.close
            if size > 0:
                ctx.market_order(candle.market, Side.LONG, size)
                self._entry_i = self._i
        return Signal.HOLD
