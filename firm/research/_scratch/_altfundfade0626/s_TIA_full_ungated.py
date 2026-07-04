"""FundingExtremeFade — fade HL funding-LEVEL extremes, PURE timed hold (carry
collection). z=(latest funding - mean168h)/std168h. short z>thr / long z<-thr.
Optional price-trend gate: skip the fade when the 168h trend-z runs hard in the
funding-implied direction (avoid shorting a sustained ramp)."""
from collections import deque
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class FundingExtremeFade(Strategy):
    EXEC_MARKET = "TIA-PERP"
    def __init__(self, win:int=168, z_thr:float=1.5, hold_h:int=48, leverage:float=0.5,
                 trend_win:int=168, vol_win:int=720, gate:float=0.0):
        self.win=win; self.z_thr=z_thr; self.hold_h=hold_h; self.leverage=leverage
        self.trend_win=trend_win; self.vol_win=vol_win; self.gate=gate
        self._fund=deque(maxlen=win); self._pos=0; self._held=0
    @property
    def name(self)->str:
        return f"FundingExtremeFade({self.EXEC_MARKET},w{self.win}h,z{self.z_thr:.1f},h{self.hold_h},g{self.gate:.1f},lev{self.leverage:.2f})"
    def reset(self)->None:
        self._fund=deque(maxlen=self.win); self._pos=0; self._held=0
    def on_candle(self, candle:Candle, history:List[Candle], ctx:Optional[object]=None)->Signal:
        if ctx is None: return Signal.HOLD
        fr=ctx.get_funding_rates(self.EXEC_MARKET, lookback=1)
        if not fr: return Signal.HOLD
        rate=fr[-1][1] if isinstance(fr[-1],(tuple,list)) else fr[-1]
        self._fund.append(rate)
        # manage open position FIRST: pure timed hold
        if self._pos!=0:
            self._held+=1
            if self._held>=self.hold_h:
                ctx.close_position(self.EXEC_MARKET); self._pos=0; self._held=0
            else:
                return Signal.HOLD
        if len(self._fund)<self.win: return Signal.HOLD
        f=list(self._fund); m=sum(f)/len(f)
        sd=math.sqrt(sum((x-m)**2 for x in f)/len(f))
        if sd<=0: return Signal.HOLD
        z=(f[-1]-m)/sd
        target = -1 if z>self.z_thr else (1 if z<-self.z_thr else 0)
        if target==0: return Signal.HOLD
        # trend gate: skip fade when price trend runs hard in funding-implied dir
        if self.gate>0 and history is not None and len(history)>=self.vol_win+1:
            closes=[c.close for c in history]
            px=closes[-1]; p0=closes[-1-self.trend_win]
            if px>0 and p0>0:
                ret=math.log(px/p0)
                sub=closes[-(self.vol_win+1):]
                rets=[math.log(b/a) for a,b in zip(sub[:-1],sub[1:]) if a>0 and b>0]
                if len(rets)>=2:
                    mu=sum(rets)/len(rets)
                    vsd=math.sqrt(sum((x-mu)**2 for x in rets)/len(rets))
                    if vsd>0:
                        tz=ret/(vsd*math.sqrt(self.trend_win))
                        # funding-implied dir: z>0 => we'd SHORT; skip if uptrend strong
                        if target==-1 and tz>self.gate: return Signal.HOLD
                        if target==1 and tz<-self.gate: return Signal.HOLD
        eq=ctx.account.equity; px=candle.close
        if px>0 and eq>0:
            size=self.leverage*eq/px
            ctx.market_order(self.EXEC_MARKET, Side.SHORT if target==-1 else Side.LONG, size)
            self._pos=target; self._held=0
        return Signal.HOLD
