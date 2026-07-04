from collections import deque
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class LinkCarryShort(Strategy):
    EXEC_MARKET = "LINK-PERP"
    MIN_HOLD_HOURS = 24
    def __init__(self, trend_hours=336, vol_hours=168, fund_hours=168,
                 target_vol=0.50, size_cap=2.0):
        self.trend_hours=trend_hours; self.vol_hours=vol_hours; self.fund_hours=fund_hours
        self.target_vol=target_vol; self.size_cap=size_cap
        self._closes=deque(maxlen=trend_hours+1); self._rets=deque(maxlen=vol_hours)
        self._prev=None; self._pos=0; self._entry=None
    @property
    def name(self): return f"LinkCarryShort(T{self.trend_hours}h,V{self.vol_hours}h,F{self.fund_hours}h,tv{self.target_vol:.2f})"
    def reset(self):
        self._closes=deque(maxlen=self.trend_hours+1); self._rets=deque(maxlen=self.vol_hours)
        self._prev=None; self._pos=0; self._entry=None
    def _av(self):
        if len(self._rets)<self.vol_hours: return None
        n=len(self._rets); m=sum(self._rets)/n; v=sum((r-m)**2 for r in self._rets)/n
        return math.sqrt(v)*math.sqrt(24*365) if v>0 else None
    def _fund_pos(self, ctx):
        try: fr=ctx.get_funding_rates(self.EXEC_MARKET, lookback=self.fund_hours)
        except Exception: return False
        if not fr: return False
        vals=[r[1] for r in fr][-self.fund_hours:]
        if not vals: return False
        return (sum(vals)/len(vals))>0.0
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        c=candle.close
        if self._prev is not None and self._prev>0 and c>0: self._rets.append(math.log(c/self._prev))
        self._prev=c; self._closes.append(c)
        if len(self._closes)<=self.trend_hours: return Signal.HOLD
        av=self._av()
        if av is None: return Signal.HOLD
        downtrend = c < self._closes[0]
        carry = self._fund_pos(ctx)
        target = -1 if (downtrend and carry) else 0
        ts=candle.ts
        if target==self._pos: return Signal.HOLD
        if self._pos!=0 and self._entry is not None and ts-self._entry < self.MIN_HOLD_HOURS*3600:
            return Signal.HOLD
        if self._pos!=0:
            ctx.close_position(self.EXEC_MARKET); self._pos=0; self._entry=None
        if target==-1 and c>0:
            frac=min(self.target_vol/av, self.size_cap); size=frac*ctx.account.equity/c
            if size>0:
                ctx.market_order(self.EXEC_MARKET, Side.SHORT, size); self._pos=-1; self._entry=ts
        return Signal.HOLD
