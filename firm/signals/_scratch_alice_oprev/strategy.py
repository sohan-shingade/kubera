"""OP-PERP weekly overreaction reversal, volatility-targeted, both-sided.

OP (Optimism) is a narrative/airdrop/token-unlock-driven L2 token whose perp is
dominated by retail momentum-chasers and event-driven flow. Over a ~1-week window
those flows overshoot the level (herding into upgrades/airdrop news, capitulation
into unlock dumps); the marginal liquidity provider that would fade the overshoot
is capacity-constrained (lumpy borrow, must carry a perp against the crowd paying
wide funding), so the overshoot corrects slowly over the following days. We fade
the trailing 1-week log-return: SHORT after a strong up-move, LONG after a strong
down-move, sized by inverse realized volatility to a constant daily risk target so
risk is held flat through OP's frequent violent vol spikes. Always deployed
(long or short); turnover ~weekly.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class OpWeeklyOverreactionReversal(Strategy):
    """Fade OP's trailing 1-week move, inverse-vol sized to constant risk."""

    MARKET = "OP-PERP"

    def __init__(
        self,
        formation_h: int = 168,
        hold_h: int = 168,
        vol_window_h: int = 168,
        rebalance_h: int = 8,
        target_daily_vol: float = 0.010,
        max_frac: float = 1.0,
        deadband: float = 0.05,
    ):
        self.formation_h = formation_h
        self.hold_h = hold_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._cur = 0.0
        self._i = 0

    @property
    def name(self) -> str:
        return (
            f"OpWeeklyOverreactionReversal(f{self.formation_h}h,h{self.hold_h}h,"
            f"tv{self.target_daily_vol:.3f})"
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

        need = max(self.formation_h, self.vol_window_h) + 2
        candles = ctx.get_candles(self.MARKET, need)
        if candles is None or len(candles) < self.formation_h + 1:
            return Signal.HOLD
        closes = [c.close for c in candles]
        px_now = closes[-1]
        px_form = closes[-1 - self.formation_h]
        if px_now <= 0 or px_form <= 0:
            return Signal.HOLD
        mom = math.log(px_now / px_form)

        sub = closes[-(self.vol_window_h + 1):]
        rets = [math.log(b / a) for a, b in zip(sub[:-1], sub[1:]) if a > 0 and b > 0]
        if len(rets) < 2:
            return Signal.HOLD
        mean = sum(rets) / len(rets)
        vol = (sum((x - mean) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD

        # REVERSAL: position opposite to trailing move.
        sign = -1.0 if mom > 0 else (1.0 if mom < 0 else 0.0)
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        target = max(-self.max_frac, min(self.max_frac, raw))

        if abs(target - self._cur) < self.deadband:
            return Signal.HOLD
        price = px_now
        if (self._cur > 0 and target <= 0) or (self._cur < 0 and target >= 0):
            if self._cur != 0:
                ctx.close_position(self.MARKET)
            self._cur = 0.0
        delta = target - self._cur
        if abs(delta) < 1e-9:
            self._cur = target
            return Signal.HOLD
        size = abs(delta) * eq / price
        if size <= 0:
            self._cur = target
            return Signal.HOLD
        ctx.market_order(self.MARKET, Side.LONG if delta > 0 else Side.SHORT, size)
        self._cur = target
        return Signal.HOLD
