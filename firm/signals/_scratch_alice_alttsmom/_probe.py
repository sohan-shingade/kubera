
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
class P(Strategy):
    def __init__(self): self.n=0; self.inc=0
    @property
    def name(self): return "P"
    def reset(self): self.n=0; self.inc=0
    def on_candle(self, candle, history, ctx=None):
        self.n+=1
        if history and history[-1].ts==candle.ts: self.inc+=1
        if self.n%5000==0: print("calls",self.n,"hist_includes_current",self.inc,"lastlen",len(history))
        return Signal.HOLD
