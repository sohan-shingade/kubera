"""FundingSlopeReversion (__MKT__) — fade the 48h-vs-168h HL funding term-structure
slope, fixed fractional notional. Ported from the approved AVAX/SOL mechanism."""
from collections import deque
from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingSlopeReversion(Strategy):
    """Fade the 48h-vs-168h HL funding-slope on __MKT__, fixed __LEV__x notional."""

    EXEC_MARKET = "__MKT__"

    def __init__(self, short_w: int = 48, long_w: int = 168, z_thr: float = 1.5,
                 hold_h: int = 24, leverage: float = __LEV__):
        self.short_w = short_w
        self.long_w = long_w
        self.z_thr = z_thr
        self.hold_h = hold_h
        self.leverage = leverage
        self._fund: deque = deque(maxlen=long_w)
        self._slope_hist: deque = deque(maxlen=long_w)
        self._pos = 0
        self._held = 0

    @property
    def name(self) -> str:
        return (f"FundingSlopeRev(__MKT__,s{self.short_w}h,l{self.long_w}h,"
                f"z{self.z_thr:.1f},h{self.hold_h},lev{self.leverage:.2f})")

    def reset(self) -> None:
        self._fund = deque(maxlen=self.long_w)
        self._slope_hist = deque(maxlen=self.long_w)
        self._pos = 0
        self._held = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        fr = ctx.get_funding_rates(self.EXEC_MARKET, lookback=1)
        if not fr:
            return Signal.HOLD
        rate = fr[-1][1] if isinstance(fr[-1], (tuple, list)) else fr[-1]
        self._fund.append(rate)
        if len(self._fund) < self.long_w:
            return Signal.HOLD
        f = list(self._fund)
        slope = sum(f[-self.short_w:]) / self.short_w - sum(f) / len(f)
        self._slope_hist.append(slope)
        if len(self._slope_hist) < self.long_w:
            return Signal.HOLD
        sh = list(self._slope_hist)
        m = sum(sh) / len(sh)
        sd = math.sqrt(sum((x - m) ** 2 for x in sh) / len(sh))
        if sd <= 0:
            return Signal.HOLD
        z = slope / sd
        if self._pos != 0:
            self._held += 1
            if self._held >= self.hold_h:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._held = 0
            else:
                return Signal.HOLD
        if self._pos == 0:
            target = -1 if z > self.z_thr else (1 if z < -self.z_thr else 0)
            if target != 0:
                eq = ctx.account.equity
                px = candle.close
                if px > 0 and eq > 0:
                    size = self.leverage * eq / px
                    side = Side.SHORT if target == -1 else Side.LONG
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = target
                    self._held = 0
        return Signal.HOLD
