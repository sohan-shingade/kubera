
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class AltResidMom(Strategy):
    BASKET = ['XRP-PERP', 'AVAX-PERP', 'OP-PERP', 'INJ-PERP', 'SUI-PERP', 'TIA-PERP', 'LINK-PERP', 'ARB-PERP']
    FORM_H = 168        # formation lookback (hours)
    REBAL_H = 168      # rebalance cadence
    K = 3                # long top-K, short bottom-K
    GROSS = 1.0        # gross leverage (sum of |weights|)

    def __init__(self):
        self._i = 0
        self._w = {}      # market -> current target fraction (signed)

    @property
    def name(self):
        return f"AltResidMom(f{self.FORM_H}h,rb{self.REBAL_H}h,K{self.K})"

    def reset(self):
        self._i = 0
        self._w = {}

    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        i = self._i; self._i = i + 1
        if i % self.REBAL_H != 0:
            return Signal.HOLD
        # trailing formation log-return per market (causal: ctx.get_candles is
        # strictly-before for extras; include primary's current via history)
        rets = {}
        for m in self.BASKET:
            cs = ctx.get_candles(m, lookback=self.FORM_H + 2)
            closes = [c.close for c in cs]
            if len(closes) < self.FORM_H + 1:
                return Signal.HOLD
            a = closes[-1 - self.FORM_H]; b = closes[-1]
            if a <= 0 or b <= 0:
                return Signal.HOLD
            rets[m] = math.log(b / a)
        if len(rets) < 2 * self.K:
            return Signal.HOLD
        mkt_mean = sum(rets.values()) / len(rets)
        resid = {m: rets[m] - mkt_mean for m in rets}   # basket-demeaned (no BTC)
        ranked = sorted(resid, key=lambda m: resid[m])    # ascending residual
        shorts = ranked[: self.K]          # weakest residual momentum -> short
        longs = ranked[-self.K:]           # strongest -> long (continuation)
        per = self.GROSS / (2.0 * self.K)
        target = {m: 0.0 for m in self.BASKET}
        for m in longs:  target[m] = +per
        for m in shorts: target[m] = -per
        self._rebalance(target, ctx)
        return Signal.HOLD

    def _rebalance(self, target, ctx):
        eq = ctx.account.equity
        if eq <= 0: return
        for m in self.BASKET:
            tgt = target.get(m, 0.0)
            cur = self._w.get(m, 0.0)
            cs = ctx.get_candles(m, lookback=1)
            if not cs: continue
            px = cs[-1].close
            if px <= 0: continue
            if (cur > 0 and tgt <= 0) or (cur < 0 and tgt >= 0):
                if cur != 0: ctx.close_position(m)
                cur = 0.0
            delta = tgt - cur
            if abs(delta) < 1e-9:
                self._w[m] = tgt; continue
            size = abs(delta) * eq / px
            if size > 0:
                ctx.market_order(m, Side.LONG if delta > 0 else Side.SHORT, size)
            self._w[m] = tgt
