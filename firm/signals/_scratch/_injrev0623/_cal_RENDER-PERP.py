
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class WeekCal(Strategy):
    EXEC_MARKET = "RENDER-PERP"
    LONG_DAYS = (4, 5)   # UTC weekday: Mon=0..Sun=6
    SHORT_DAYS = (3, 6)
    def __init__(self): self._cur=0.0
    @property
    def name(self): return "WeekCal(RENDER-PERP,L(4, 5)S(3, 6))"
    def reset(self): self._cur=0.0
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        wd = (candle.ts // 86400 + 3) % 7  # UTC weekday Mon=0 (epoch=Thu)
        tgt = 1.0 if wd in self.LONG_DAYS else (-1.0 if wd in self.SHORT_DAYS else 0.0)
        if tgt==self._cur: return Signal.HOLD
        cur=self._cur
        if (cur>0 and tgt<=0) or (cur<0 and tgt>=0):
            if cur!=0: ctx.close_position(self.EXEC_MARKET)
            cur=0.0; self._cur=0.0
        delta=tgt-cur
        if abs(delta)<1e-9: return Signal.HOLD
        eq=ctx.account.equity; px=candle.close
        if eq<=0 or px<=0: return Signal.HOLD
        size=abs(delta)*eq/px
        ctx.market_order(self.EXEC_MARKET, Side.LONG if delta>0 else Side.SHORT, size)
        self._cur=tgt
        return Signal.HOLD
