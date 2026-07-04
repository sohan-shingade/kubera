"""Multi-market funding-term-structure SLOPE FADE basket, vol-targeted, equal-risk-weight.

Per name: when short-window avg funding pulls far above (below) its long-window
average, the levered-long (short) crowd is freshly crowding in and over-paying
carry; basis/MM desks fade the spike as funding reverts toward its trailing mean.
Position per leg = -sign(slope), inverse-vol sized to constant daily risk, combined
equal-risk-weight across the basket. Multi-market so the bridge uses the Python
context path (funding is only visible there; single-market uses the Rust stub that
returns no funding). Per-market funding is read via ctx.get_funding_rates(market,...)
which the FundingLedger keys by market (no cross-market clobber).
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingLevelCarryBasket(Strategy):
    """Equal-risk-weight funding-slope fade across a liquid alt basket."""

    MARKETS = ("LINK-PERP", "AVAX-PERP", "DOGE-PERP", "XRP-PERP")

    def __init__(
        self,
        short_h: int = 24,
        long_h: int = 168,
        vol_window_h: int = 168,
        rebalance_h: int = 8,
        entry_z: float = 0.5,
        target_daily_vol: float = 0.006,
        max_frac: float = 0.5,
        deadband: float = 0.05,
        follow: float = -1.0,
    ):
        self.short_h = short_h
        self.long_h = long_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.entry_z = entry_z
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self.follow = follow
        self._cur = {m: 0.0 for m in self.MARKETS}
        self._i = 0

    @property
    def name(self) -> str:
        return (
            f"FundingLevelCarryBasket(LINK+AVAX+DOGE+XRP,s{self.short_h}/l{self.long_h},"
            f"z{self.entry_z},tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._cur = {m: 0.0 for m in self.MARKETS}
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
        for m in self.MARKETS:
            target = self._target_frac(m, ctx)
            if target is None:
                continue
            self._rebalance(m, target, eq, ctx)
        return Signal.HOLD

    def _target_frac(self, market, ctx):
        fr = ctx.get_funding_rates(market, self.long_h + 2)
        if not fr or len(fr) < self.short_h + 1:
            return None
        rates = [r for (_ts, r) in fr][:-1]  # LAG 1 bar: exclude current-ts funding (look-ahead guard)
        level = sum(rates[-self.short_h:]) / self.short_h   # smoothed current funding
        long_sub = rates[-self.long_h:]
        mean = sum(long_sub) / len(long_sub)
        sd = (sum((x - mean) ** 2 for x in long_sub) / len(long_sub)) ** 0.5
        if sd <= 0:
            return None
        if abs(level / sd) < self.entry_z:
            return 0.0
        candles = ctx.get_candles(market, self.vol_window_h + 2)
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
        # DIRECTION: self.follow=+1 rides the crowd (long high-funding), -1 collects carry (short high-funding)
        sign = self.follow * (1.0 if level > 0 else -1.0)
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        return max(-self.max_frac, min(self.max_frac, raw))

    def _rebalance(self, market, target, equity, ctx):
        candles = ctx.get_candles(market, 2)
        if not candles:
            return
        price = candles[-1].close
        if price <= 0:
            return
        cur = self._cur[market]
        if abs(target - cur) < self.deadband:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(market)
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur[market] = target
            return
        size = abs(delta) * (equity / len(self.MARKETS)) / price
        if size <= 0:
            self._cur[market] = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(market, side, size)
        self._cur[market] = target
