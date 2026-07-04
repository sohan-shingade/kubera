"""VolTargetTSMOM single-market — sign of 336h log-return, inverse-vol sized to
constant daily risk, 8h rebalance, both-sides. Deterministic deadband state."""
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class VolTargetTSMOM(Strategy):
    EXEC_MARKET = "LINK-PERP"
    def __init__(self, formation_h:int=336, vol_window_h:int=336, rebalance_h:int=8,
                 target_daily_vol:float=0.008, max_frac:float=1.0, deadband:float=0.05):
        self.formation_h=formation_h; self.vol_window_h=vol_window_h; self.rebalance_h=rebalance_h
        self.target_daily_vol=target_daily_vol; self.max_frac=max_frac; self.deadband=deadband
        self._cur=0.0; self._i=0
    @property
    def name(self)->str:
        return f"VolTargetTSMOM({self.EXEC_MARKET},f{self.formation_h}h,rb{self.rebalance_h}h,tv{self.target_daily_vol:.3f})"
    def reset(self)->None:
        self._cur=0.0; self._i=0
    def on_candle(self, candle:Candle, history:List[Candle], ctx:Optional[object]=None)->Signal:
        if ctx is None: return Signal.HOLD
        i=self._i; self._i=i+1
        if i % self.rebalance_h != 0: return Signal.HOLD
        eq=ctx.account.equity
        if eq<=0: return Signal.HOLD
        if history is None or len(history)<self.formation_h+1: return Signal.HOLD
        closes=[c.close for c in history]
        px=closes[-1]; pf=closes[-1-self.formation_h]
        if px<=0 or pf<=0: return Signal.HOLD
        mom=math.log(px/pf)
        sub=closes[-(self.vol_window_h+1):]
        rets=[math.log(b/a) for a,b in zip(sub[:-1],sub[1:]) if a>0 and b>0]
        if len(rets)<2: return Signal.HOLD
        mean=sum(rets)/len(rets)
        vol=(sum((x-mean)**2 for x in rets)/len(rets))**0.5
        if vol<=0: return Signal.HOLD
        sign=1.0 if mom>0 else (-1.0 if mom<0 else 0.0)
        target=max(-self.max_frac,min(self.max_frac, sign*self.target_daily_vol/(vol*math.sqrt(24.0))))
        cur=self._cur
        if abs(target-cur)<self.deadband: return Signal.HOLD
        if (cur>0 and target<=0) or (cur<0 and target>=0):
            if cur!=0: ctx.close_position(self.EXEC_MARKET)
            cur=0.0
        delta=target-cur
        if abs(delta)<1e-9: self._cur=target; return Signal.HOLD
        size=abs(delta)*eq/px
        if size<=0: self._cur=target; return Signal.HOLD
        ctx.market_order(self.EXEC_MARKET, Side.LONG if delta>0 else Side.SHORT, size)
        self._cur=target
        return Signal.HOLD
