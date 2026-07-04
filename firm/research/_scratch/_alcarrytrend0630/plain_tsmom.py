"""Plain 336h TSMOM on ARB — NO funding gate. Control to test if the funding
gate in the carry-aware version is load-bearing (distinct) or redundant (dup)."""
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
class PlainTsmom(Strategy):
    def __init__(self, trend_lb: int = 336, alloc: float = 0.15):
        self.trend_lb = trend_lb; self.alloc = alloc
    @property
    def name(self) -> str: return f"PlainTsmom(t{self.trend_lb}h)"
    def reset(self) -> None: pass
    def _cur(self, ctx, market):
        for p in ctx.positions:
            mkt=p.get("market") if isinstance(p,dict) else getattr(p,"market",None)
            if mkt!=market: continue
            side=str(p.get("side") if isinstance(p,dict) else getattr(p,"side",None)).lower()
            return 1 if "long" in side else -1
        return 0
    def on_candle(self, candle, history, ctx=None):
        if ctx is None or len(history) < self.trend_lb+1: return Signal.HOLD
        t = history[-1].close - history[-1-self.trend_lb].close
        target = (t>0)-(t<0)
        cur=self._cur(ctx,candle.market)
        if target==cur: return Signal.HOLD
        if cur!=0: ctx.close_position(candle.market)
        if target!=0:
            size=(ctx.account.cash*self.alloc)/candle.close
            if size>0: ctx.market_order(candle.market, Side.LONG if target>0 else Side.SHORT, size)
        return Signal.HOLD
