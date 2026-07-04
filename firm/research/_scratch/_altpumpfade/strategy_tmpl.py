from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltPumpFade(Strategy):
    """Short alt-perp pumps: fade large 24h up-moves, collect funding longs pay.

    Asymmetric short-only mean-reversion. Enter SHORT after a >thr 24h pump while
    flat, hold H hours, then close. Re-arms on the next pump.
    """

    PUMP_THR = __PUMP_THR__   # 24h return that defines a pump
    HOLD_H = __HOLD_H__       # bars (hourly) to hold the short
    SIZE_FRAC = 0.95          # fraction of cash deployed per short

    def __init__(self) -> None:
        self._entry_i: Optional[int] = None
        self._i = 0

    @property
    def name(self) -> str:
        return f"AltPumpFade(thr={self.PUMP_THR},H={self.HOLD_H})"

    def reset(self) -> None:
        self._entry_i = None
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        self._i += 1
        if ctx is None or len(history) < 25:
            return Signal.HOLD

        have_pos = any(p.market == candle.market for p in ctx.positions)

        # Exit: time-stop.
        if have_pos:
            if self._entry_i is not None and (self._i - self._entry_i) >= self.HOLD_H:
                ctx.close_position(candle.market)
                self._entry_i = None
            return Signal.HOLD

        # Entry: 24h pump while flat -> short.
        r24 = candle.close / history[-25].close - 1.0
        if r24 > self.PUMP_THR:
            size = (ctx.account.cash * self.SIZE_FRAC) / candle.close
            if size > 0:
                ctx.market_order(candle.market, Side.SHORT, size)
                self._entry_i = self._i
        return Signal.HOLD
