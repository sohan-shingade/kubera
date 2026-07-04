from collections import deque
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
_DAY_S = 86400
class AltUpReversalShort(Strategy):
    EXEC_MARKET = "DOGE-PERP"
    def __init__(self, n_days=3, z_win=90, k=1.5, hold_days=3, target_vol=0.50, size_cap=2.0):
        self.n_days=n_days; self.z_win=z_win; self.k=k; self.hold_days=hold_days
        self.target_vol=target_vol; self.size_cap=size_cap; self.reset()
    @property
    def name(self): return f"AltUpReversalShort({self.EXEC_MARKET},N{self.n_days}d,z{self.z_win}d,k{self.k},H{self.hold_days}d)"
    def reset(self):
        self._cur_day=None; self._day_close=0.0
        self._daily_lr=deque(maxlen=self.z_win+self.n_days+5)
        self._prev_day_close=None; self._pos=0; self._bars_held=0
        self._hold_bars=self.hold_days*24
    def _cum_z(self):
        lr=list(self._daily_lr)
        if len(lr)<self.z_win+self.n_days: return None
        cum=[sum(lr[i-self.n_days+1:i+1]) for i in range(len(lr))]
        rec=cum[-self.z_win:]; mu=sum(rec)/len(rec)
        var=sum((x-mu)**2 for x in rec)/len(rec); sd=math.sqrt(var)
        return None if sd<=0 else (cum[-1]-mu)/sd
    def _ann_vol(self):
        lr=list(self._daily_lr)[-self.z_win:]
        if len(lr)<self.z_win: return None
        mu=sum(lr)/len(lr); var=sum((r-mu)**2 for r in lr)/len(lr)
        return None if var<=0 else math.sqrt(var)*math.sqrt(365.0)
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        day=int(candle.ts//_DAY_S)
        if self._pos!=0:
            self._bars_held+=1
            if self._bars_held>=self._hold_bars:
                ctx.close_position(self.EXEC_MARKET); self._pos=0; self._bars_held=0
        if self._cur_day is None:
            self._cur_day=day; self._day_close=candle.close; return Signal.HOLD
        if day==self._cur_day:
            self._day_close=candle.close; return Signal.HOLD
        if self._prev_day_close and self._prev_day_close>0 and self._day_close>0:
            self._daily_lr.append(math.log(self._day_close/self._prev_day_close))
        self._prev_day_close=self._day_close; self._cur_day=day; self._day_close=candle.close
        if self._pos!=0: return Signal.HOLD
        z=self._cum_z(); av=self._ann_vol()
        if z is None or av is None: return Signal.HOLD
        close=candle.close
        if z<=self.k or close<=0: return Signal.HOLD
        frac=min(self.target_vol/av, self.size_cap)
        size=frac*ctx.account.equity/close
        if size<=0: return Signal.HOLD
        ctx.market_order(self.EXEC_MARKET, Side.SHORT, size); self._pos=-1; self._bars_held=0
        return Signal.HOLD
