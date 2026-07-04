"""BtcFundingExtremeFade — fade HL funding-LEVEL extremes on BTC-PERP."""
from collections import deque
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class BtcFundingExtremeFade(Strategy):
    EXEC_MARKET = "BTC-PERP"
    def __init__(self, win: int = 168, z_thr: float = 2.0, hold_h: int = 24, leverage: float = 0.9):
        self.win=win; self.z_thr=z_thr; self.hold_h=hold_h; self.leverage=leverage
        self._fund=deque(maxlen=win); self._pos=0; self._held=0
    @property
    def name(self)->str:
        return f"BtcFundingExtremeFade(w{self.win}h,z{self.z_thr:.1f},h{self.hold_h},lev{self.leverage:.2f})"
    def reset(self)->None:
        self._fund=deque(maxlen=self.win); self._pos=0; self._held=0
    def on_candle(self, candle:Candle, history:List[Candle], ctx:Optional[object]=None)->Signal:
        if ctx is None: return Signal.HOLD
        fr=ctx.get_funding_rates(self.EXEC_MARKET, lookback=1)
        if not fr: return Signal.HOLD
        rate=fr[-1][1] if isinstance(fr[-1],(tuple,list)) else fr[-1]
        self._fund.append(rate)
        if len(self._fund)<self.win: return Signal.HOLD
        f=list(self._fund); m=sum(f)/len(f)
        sd=math.sqrt(sum((x-m)**2 for x in f)/len(f))
        if sd<=0: return Signal.HOLD
        z=(f[-1]-m)/sd
        if self._pos!=0:
            self._held+=1
            # exit on timed hold OR funding z reverts toward zero against held side
            revert=(self._pos==-1 and z<=0.0) or (self._pos==1 and z>=0.0)
            if self._held>=self.hold_h or revert:
                ctx.close_position(self.EXEC_MARKET); self._pos=0; self._held=0
            else:
                return Signal.HOLD
        if self._pos==0:
            target = -1 if z>self.z_thr else (1 if z<-self.z_thr else 0)
            if target!=0:
                eq=ctx.account.equity; px=candle.close
                if px>0 and eq>0:
                    size=self.leverage*eq/px
                    ctx.market_order(self.EXEC_MARKET, Side.SHORT if target==-1 else Side.LONG, size)
                    self._pos=target; self._held=0
        return Signal.HOLD
