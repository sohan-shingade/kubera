"""Generic vol-target TSMOM (test harness — trades candle.market)."""
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class GenVolTargetTSMOM(Strategy):
    def __init__(self, formation_h=336, vol_window_h=336, rebalance_h=8,
                 target_daily_vol=0.009, band=0.01, max_frac=1.0):
        self.formation_h = formation_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.band = band
        self.max_frac = max_frac
        self._cur_frac = 0.0
        self._i = 0
        self._mkt = None

    @property
    def name(self):
        return f"GenVolTargetTSMOM(f{self.formation_h}h,rb{self.rebalance_h}h)"

    def reset(self):
        self._cur_frac = 0.0
        self._i = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        self._mkt = candle.market
        i = self._i
        self._i = i + 1
        need = max(self.formation_h, self.vol_window_h) + 1
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD
        closes = [c.close for c in history[-need:]] + [candle.close]
        px_now = closes[-1]; px_form = closes[-1 - self.formation_h]
        if px_now <= 0 or px_form <= 0:
            return Signal.HOLD
        mom = math.log(px_now / px_form)
        rets = []
        sub = closes[-(self.vol_window_h + 1):]
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD
        sign = 1.0 if mom > 0 else (-1.0 if mom < 0 else 0.0)
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        target = max(-self.max_frac, min(self.max_frac, raw))
        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target, price, ctx):
        if price <= 0:
            return
        cur = self._cur_frac
        if (cur == 0.0 or (cur > 0) == (target > 0)) and abs(target - cur) < self.band:
            return
        eq = ctx.account.equity
        if eq <= 0:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self._mkt)
            self._cur_frac = 0.0; cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        ctx.market_order(self._mkt, Side.LONG if delta > 0 else Side.SHORT, size)
        self._cur_frac = target
