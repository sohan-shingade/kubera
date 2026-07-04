from collections import deque
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
class AvaxFundingSlopeReversion(Strategy):
    EXEC_MARKET="AVAX-PERP"
    def __init__(self, short_w=48, long_w=168, z_thr=1.5, hold_h=24, vol_w=168, target_vol=0.4, size_cap=1.0):
        self.short_w=short_w; self.long_w=long_w; self.z_thr=z_thr; self.hold_h=hold_h
        self.vol_w=vol_w; self.target_vol=target_vol; self.size_cap=size_cap
        self._fund=deque(maxlen=long_w); self._sh=deque(maxlen=long_w); self._rets=deque(maxlen=vol_w)
        self._pc=None; self._pos=0; self._held=0
    @property
    def name(self): return f"AvaxFSR(s48,tv{{self.target_vol:.2f}})"
    def reset(self):
        self._fund=deque(maxlen=self.long_w); self._sh=deque(maxlen=self.long_w); self._rets=deque(maxlen=self.vol_w)
        self._pc=None; self._pos=0; self._held=0
    def _av(self):
        if len(self._rets)<self.vol_w: return None
        n=len(self._rets); m=sum(self._rets)/n; v=sum((r-m)**2 for r in self._rets)/n
        return math.sqrt(v)*math.sqrt(24*365) if v>0 else None
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        c=candle.close
        if self._pc and self._pc>0 and c>0: self._rets.append(math.log(c/self._pc))
        self._pc=c
        fr=ctx.get_funding_rates(self.EXEC_MARKET, lookback=1)
        if not fr: return Signal.HOLD
        rate=fr[-1][1] if isinstance(fr[-1],(tuple,list)) else fr[-1]
        self._fund.append(rate)
        if len(self._fund)<self.long_w: return Signal.HOLD
        f=list(self._fund); slope=sum(f[-self.short_w:])/self.short_w - sum(f)/len(f)
        self._sh.append(slope)
        if len(self._sh)<self.long_w: return Signal.HOLD
        sh=list(self._sh); m=sum(sh)/len(sh); sd=math.sqrt(sum((x-m)**2 for x in sh)/len(sh))
        if sd<=0: return Signal.HOLD
        z=slope/sd
        if self._pos!=0:
            self._held+=1
            if self._held>=self.hold_h: ctx.close_position(self.EXEC_MARKET); self._pos=0; self._held=0
            else: return Signal.HOLD
        if self._pos==0:
            t=-1 if z>self.z_thr else (1 if z<-self.z_thr else 0)
            if t!=0:
                av=self._av()
                if av is None or c<=0: return Signal.HOLD
                frac=min(self.target_vol/av, self.size_cap)
                size=frac*ctx.account.equity/c
                if size>0:
                    ctx.market_order(self.EXEC_MARKET, Side.SHORT if t==-1 else Side.LONG, size)
                    self._pos=t; self._held=0
        return Signal.HOLD
