"""XRP capitulation-bounce with volatility-targeted sizing."""
from collections import deque
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class XrpCapitulationBounceVT(Strategy):
    EXEC_MARKET = "XRP-PERP"
    def __init__(self, window: int = 168, thr: float = 0.65, hold: int = 72,
                 target_vol: float = 0.40, max_frac: float = 1.0):
        self.window=window; self.thr=thr; self.hold=hold
        self.target_vol=target_vol; self.max_frac=max_frac
        self._sq=deque(); self._sum_sq=0.0; self._sum_down=0.0
        self._rets=deque(); self._prev_close=None
        self._hold_left=0; self._pos=0; self._cur_size=0.0
    @property
    def name(self)->str:
        return f"XrpCapBounceVT(W{self.window}h,thr{self.thr:g},H{self.hold}h,tv{self.target_vol:g})"
    def reset(self)->None:
        self._sq=deque(); self._sum_sq=0.0; self._sum_down=0.0
        self._rets=deque(); self._prev_close=None
        self._hold_left=0; self._pos=0; self._cur_size=0.0
    def _update(self, close: float):
        if self._prev_close is None or self._prev_close<=0 or close<=0:
            self._prev_close=close; return None,None
        r=math.log(close/self._prev_close); self._prev_close=close
        r2=r*r; down=r2 if r<0 else 0.0
        self._sq.append((r2,down)); self._sum_sq+=r2; self._sum_down+=down
        self._rets.append(r)
        if len(self._sq)>self.window:
            o2,od=self._sq.popleft(); self._sum_sq-=o2; self._sum_down-=od
            self._rets.popleft()
        if len(self._sq)<self.window or self._sum_sq<=0:
            return None,None
        share=self._sum_down/self._sum_sq
        n=len(self._rets); mean=sum(self._rets)/n
        var=sum((x-mean)**2 for x in self._rets)/n
        rvol=math.sqrt(var)*math.sqrt(8760.0)
        return share,rvol
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        share,rvol=self._update(candle.close)
        if share is None: return Signal.HOLD
        if share>self.thr: self._hold_left=self.hold
        want=self._hold_left>0
        if self._hold_left>0: self._hold_left-=1
        tgt_size=0.0
        if want and rvol and rvol>0:
            tgt_size=min(self.max_frac, self.target_vol/rvol)
        price=candle.close
        if not want and self._pos!=0:
            ctx.close_position(self.EXEC_MARKET); self._pos=0; self._cur_size=0.0
        elif want and price>0:
            # rebalance if size drifts materially (keeps turnover up under vol-target)
            if self._pos==0 or abs(tgt_size-self._cur_size)>0.10*max(self._cur_size,1e-9):
                if self._pos!=0:
                    ctx.close_position(self.EXEC_MARKET); self._pos=0
                size=tgt_size*ctx.account.equity/price
                if size>0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos=1; self._cur_size=tgt_size
        return Signal.HOLD
