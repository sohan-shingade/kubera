
from __future__ import annotations
import math
from typing import Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Signal, Side

class SolBtcEthMomRotate(Strategy):
    MARKETS = ("SOL-PERP", "BTC-PERP", "ETH-PERP")
    def __init__(self, fund_lb=24, hold=24, position_frac=0.4):
        self.fund_lb = int(fund_lb); self.hold = int(hold)
        self.position_frac = float(position_frac)
        self.bar_count = 0; self.last_rebal_bar = -10**9
        self.long_market = None; self.short_market = None
    @property
    def name(self): return f"SolBtcEthMomRotate(flb={self.fund_lb},h={self.hold})"
    def reset(self):
        self.bar_count = 0; self.last_rebal_bar = -10**9
        self.long_market = None; self.short_market = None
    def _safe_order(self, ctx, m, s, sz, t):
        try: ctx.market_order(m, s, sz, tag=t); return True
        except Exception: return False
    def _safe_close(self, ctx, m):
        try: ctx.close_position(m)
        except Exception: pass
    def on_candle(self, candle, history, ctx=None):
        self.bar_count += 1
        if ctx is None: return Signal.HOLD
        if self.bar_count - self.last_rebal_bar < self.hold: return Signal.HOLD
        means = {}
        for m in self.MARKETS:
            try: fr = ctx.get_funding_rates(m, lookback=self.fund_lb)
            except Exception: fr = None
            if not fr or len(fr) < self.fund_lb: return Signal.HOLD
            rates = np.asarray([float(r[1]) for r in fr], dtype=float)
            if not np.isfinite(rates).all(): return Signal.HOLD
            means[m] = float(np.mean(rates))
        ranked = sorted(means.items(), key=lambda kv: kv[1])
        # MOMENTUM: long highest funding, short lowest
        new_short = ranked[0][0]; new_long = ranked[-1][0]
        if self.long_market is not None and self.long_market != new_long:
            self._safe_close(ctx, self.long_market); self.long_market = None
        if self.short_market is not None and self.short_market != new_short:
            self._safe_close(ctx, self.short_market); self.short_market = None
        try: equity = float(ctx.account.equity)
        except Exception: return Signal.HOLD
        if equity <= 0: return Signal.HOLD
        if self.long_market != new_long:
            cs = ctx.get_candles(new_long, lookback=2)
            if cs:
                price = float(cs[-1].close)
                if price > 0:
                    sz = (equity * self.position_frac) / price
                    if sz > 0 and self._safe_order(ctx, new_long, Side.LONG, sz, "xsm_long"):
                        self.long_market = new_long
        if self.short_market != new_short:
            cs = ctx.get_candles(new_short, lookback=2)
            if cs:
                price = float(cs[-1].close)
                if price > 0:
                    sz = (equity * self.position_frac) / price
                    if sz > 0 and self._safe_order(ctx, new_short, Side.SHORT, sz, "xsm_short"):
                        self.short_market = new_short
        self.last_rebal_bar = self.bar_count
        return Signal.HOLD
