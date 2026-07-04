
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
class DonchianBreak(Strategy):
    def __init__(self, entry:int=168, exit:int=48, size:float=0.95, market:str="BNB-PERP"):
        self.entry=entry; self.exit=exit; self.size=size; self.market=market
    @property
    def name(self): return f"DonchianBreak({self.entry}/{self.exit})"
    def reset(self): pass
    def _side(self,ctx):
        for p in ctx.positions:
            if p.size!=0: return p.side
        return None
    def on_candle(self, candle, history, ctx=None):
        if ctx is None or len(history)<self.entry+1: return Signal.HOLD
        h=history[:-1]
        hi=max(c.high for c in h[-self.entry:]); lo=min(c.low for c in h[-self.entry:])
        xh=max(c.high for c in h[-self.exit:]); xl=min(c.low for c in h[-self.exit:])
        cur=self._side(ctx); px=candle.close
        target=cur
        if px>hi: target=Side.LONG
        elif px<lo: target=Side.SHORT
        elif cur==Side.LONG and px<xl: target=None
        elif cur==Side.SHORT and px>xh: target=None
        if target==cur: return Signal.HOLD
        if cur is not None: ctx.close_position(self.market)
        if target is not None:
            sz=(ctx.account.equity*self.size)/px
            if sz>0: ctx.market_order(self.market,target,sz)
        return Signal.HOLD
