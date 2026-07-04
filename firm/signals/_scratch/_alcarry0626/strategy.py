"""Single-market perp funding-carry harvest, vol-targeted.

Hold the side that GETS PAID by funding: when trailing funding is positive
(crowded levered longs paying shorts), be SHORT to collect; when negative, be
LONG. Sign from a smoothed trailing funding buffer (self-accumulated each bar
from ctx.get_funding_rate()). Inverse-vol sized to a constant daily risk target,
rebalanced every `rebalance_h`. Continuously deployed.
"""

from typing import List, Optional
from collections import deque
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingCarryHarvest(Strategy):
    """Hold the funding-paid side of one perp, inverse-vol sized."""

    def __init__(
        self,
        market: str = "TIA-PERP",
        funding_smooth_h: int = 168,
        vol_window_h: int = 336,
        rebalance_h: int = 8,
        target_daily_vol: float = 0.006,
        max_frac: float = 1.0,
        deadband: float = 0.05,
    ):
        self.market = market
        self.funding_smooth_h = funding_smooth_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._fbuf = deque(maxlen=funding_smooth_h)
        self._cur_frac = 0.0
        self._i = 0

    @property
    def name(self) -> str:
        return (f"FundingCarryHarvest({self.market},fs{self.funding_smooth_h}h,"
                f"rb{self.rebalance_h}h,tv{self.target_daily_vol:.3f})")

    def reset(self) -> None:
        self._fbuf = deque(maxlen=self.funding_smooth_h)
        self._cur_frac = 0.0
        self._i = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # accumulate current funding rate every bar
        fr = ctx.get_funding_rate(self.market)
        if fr is not None:
            try:
                self._fbuf.append(float(fr))
            except (TypeError, ValueError):
                pass
        i = self._i
        self._i = i + 1
        if i % self.rebalance_h != 0:
            return Signal.HOLD
        if len(self._fbuf) < self.funding_smooth_h:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        fsm = sum(self._fbuf) / len(self._fbuf)
        # carry: be SHORT when funding positive (collect), LONG when negative
        sign = -1.0 if fsm > 0 else (1.0 if fsm < 0 else 0.0)

        closes = [c.close for c in history[-(self.vol_window_h + 1):]]
        if len(closes) < 3:
            return Signal.HOLD
        rets = []
        for a, b in zip(closes[:-1], closes[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        mean = sum(rets) / len(rets)
        vol = (sum((x - mean) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD

        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        target = max(-self.max_frac, min(self.max_frac, raw))

        price = history[-1].close
        if price <= 0:
            return Signal.HOLD
        cur = self._cur_frac
        if abs(target - cur) < self.deadband:
            return Signal.HOLD
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.market)
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur_frac = target
            return Signal.HOLD
        size = abs(delta) * eq / price
        if size > 0:
            ctx.market_order(self.market, Side.LONG if delta > 0 else Side.SHORT, size)
        self._cur_frac = target
        return Signal.HOLD
