"""Single-market funding-term-structure SLOPE FADE, vol-targeted, always-deployed.

When short-window average funding rises far above its long-window average, the
levered-long crowd is freshly crowding in and over-paying carry; basis desks fade
the spike as funding reverts toward its trailing mean. Position = -sign(slope),
sized inverse-vol to a constant daily risk target, rebalanced on a slow clock with
a deadband so turnover stays sane. Single market (avoids the multi-market funding
clobber in the bridge ctx).
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingSlopeFade(Strategy):
    """Fade funding-term-structure slope on one market, inverse-vol sized."""

    def __init__(
        self,
        market: str = "LINK-PERP",
        short_h: int = 24,
        long_h: int = 168,
        vol_window_h: int = 168,
        rebalance_h: int = 8,
        entry_z: float = 0.5,        # |slope|/slope_sd must exceed this to hold a position
        target_daily_vol: float = 0.010,
        max_frac: float = 1.0,
        deadband: float = 0.05,
    ):
        self.market = market
        self.short_h = short_h
        self.long_h = long_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.entry_z = entry_z
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._cur = 0.0
        self._i = 0

    @property
    def name(self) -> str:
        return (
            f"FundingSlopeFade({self.market},s{self.short_h}/l{self.long_h},"
            f"z{self.entry_z},tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._cur = 0.0
        self._i = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1
        if i % self.rebalance_h != 0:
            return Signal.HOLD
        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        target = self._target_frac(ctx)
        if target is None:
            return Signal.HOLD
        self._rebalance(target, eq, ctx)
        return Signal.HOLD

    def _target_frac(self, ctx):
        fr = ctx.get_funding_rates(self.market, self.long_h + 2)
        if not fr or len(fr) < self.long_h + 1:
            return None
        rates = [r for (_ts, r) in fr]
        short_avg = sum(rates[-self.short_h:]) / self.short_h
        long_sub = rates[-self.long_h:]
        long_avg = sum(long_sub) / len(long_sub)
        slope = short_avg - long_avg
        mean = sum(long_sub) / len(long_sub)
        sd = (sum((x - mean) ** 2 for x in long_sub) / len(long_sub)) ** 0.5
        if sd <= 0:
            return None
        z = slope / sd
        if abs(z) < self.entry_z:
            return 0.0  # flat in the dead zone

        # realized vol of price for inverse-vol sizing
        candles = ctx.get_candles(self.market, self.vol_window_h + 2)
        if candles is None or len(candles) < self.vol_window_h + 1:
            return None
        closes = [c.close for c in candles][-(self.vol_window_h + 1):]
        rets = [math.log(b / a) for a, b in zip(closes[:-1], closes[1:]) if a > 0 and b > 0]
        if len(rets) < 2:
            return None
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return None

        sign = -1.0 if slope > 0 else 1.0   # FADE the slope
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        return max(-self.max_frac, min(self.max_frac, raw))

    def _rebalance(self, target, equity, ctx):
        candles = ctx.get_candles(self.market, 2)
        if not candles:
            return
        price = candles[-1].close
        if price <= 0:
            return
        cur = self._cur
        if abs(target - cur) < self.deadband:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.market)
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur = target
            return
        size = abs(delta) * equity / price
        if size <= 0:
            self._cur = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.market, side, size)
        self._cur = target
