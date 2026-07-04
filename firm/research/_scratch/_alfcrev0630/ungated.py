"""Ungated 3h thrust-fade control (NO funding gate) — tests if the funding
crowding gate is load-bearing on ARB."""
from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
class UngatedThrustFade(Strategy):
    def __init__(self, thrust_lb=3, vol_lb=168, z_thresh=1.5, hold=24, capital_frac=0.28):
        self.thrust_lb=thrust_lb; self.vol_lb=vol_lb; self.z_thresh=z_thresh
        self.hold=hold; self.capital_frac=capital_frac; self.reset()
    @property
    def name(self): return f"UngatedThrustFade(lb{self.thrust_lb}h,z{self.z_thresh},H{self.hold}h)"
    def reset(self): self._side=0; self._hold_left=0
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        if self._hold_left>0:
            self._hold_left-=1
            if self._hold_left==0: ctx.close_position(candle.market); self._side=0
            return Signal.HOLD
        need=self.vol_lb+self.thrust_lb+2
        if len(history)<need: return Signal.HOLD
        closes=np.array([c.close for c in history],dtype=float)
        rets=np.diff(np.log(closes))
        vol=rets[-self.vol_lb:].std()
        if vol<=0: return Signal.HOLD
        z=rets[-self.thrust_lb:].sum()/(vol*np.sqrt(self.thrust_lb))
        target=0
        if z>self.z_thresh: target=-1
        elif z<-self.z_thresh: target=1
        if target==0: return Signal.HOLD
        size=(ctx.account.cash*self.capital_frac)/candle.close
        if size<=0: return Signal.HOLD
        ctx.market_order(candle.market, Side.LONG if target==1 else Side.SHORT, size)
        self._side=target; self._hold_left=self.hold
        return Signal.HOLD
