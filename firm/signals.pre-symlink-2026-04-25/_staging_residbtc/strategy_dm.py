from __future__ import annotations
import math
from typing import Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Signal, Side

class SolDailyMomentum(Strategy):
    def __init__(self):
        self.lb = 20; self.z = 1.0; self.hold = 5; self.position_frac = 0.5
        self.entry_side = None; self.entry_bar = -1; self.bar_count = 0
    @property
    def name(self): return f"SolDailyMomentum(lb={self.lb},z={self.z},h={self.hold})"
    def reset(self):
        self.entry_side = None; self.entry_bar = -1; self.bar_count = 0
    def on_candle(self, candle, history, ctx=None):
        self.bar_count += 1
        if self.entry_side is not None:
            if self.bar_count - self.entry_bar >= self.hold:
                try: ctx.close_position("SOL-PERP")
                except Exception: pass
                self.entry_side = None; self.entry_bar = -1
            return Signal.HOLD
        if len(history) < self.lb + 1 or ctx is None:
            return Signal.HOLD
        closes = np.asarray([c.close for c in history[-(self.lb+1):]], dtype=float)
        if (closes <= 0).any(): return Signal.HOLD
        win = closes[:-1]
        mu = float(np.mean(win)); sd = float(np.std(win, ddof=0))
        if sd <= 0.0: return Signal.HOLD
        z = (float(closes[-1]) - mu) / sd
        if not math.isfinite(z) or abs(z) < self.z: return Signal.HOLD
        target = Side.LONG if z > 0 else Side.SHORT  # ride
        try: equity = float(ctx.account.equity)
        except Exception: return Signal.HOLD
        price = float(candle.close)
        if price <= 0 or equity <= 0: return Signal.HOLD
        size = (equity * self.position_frac) / price
        if size <= 0: return Signal.HOLD
        try: ctx.market_order("SOL-PERP", target, size, tag="dm")
        except Exception: return Signal.HOLD
        self.entry_side = target; self.entry_bar = self.bar_count
        return Signal.HOLD
