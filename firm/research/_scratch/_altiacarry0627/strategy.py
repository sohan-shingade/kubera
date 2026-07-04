from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class TiaCarryAwareTrend(Strategy):
    """Follow the 2-week TIA trend ONLY when funding pays you to hold that side.

    Mechanism: crypto-perp trend-followers bleed funding because the trending
    side is usually the crowded side that PAYS funding (longs pay in an uptrend,
    shorts pay in a downtrend). This strategy takes the 336h (2-week) trend
    direction, but only when the funding-collecting side AGREES with the trend
    (i.e. the crowd is leaning the OTHER way and paying us to ride the move).
    When the trend side would have to pay funding, we stand aside. ~47% deployed.
    """

    def __init__(self, trend_lb: int = 336, fund_span: int = 24, alloc: float = 0.15):
        self.trend_lb = trend_lb
        self.fund_span = fund_span
        self.alloc = alloc

    @property
    def name(self) -> str:
        return f"TiaCarryAwareTrend(t{self.trend_lb}h,f{self.fund_span}h)"

    def reset(self) -> None:
        pass

    def _current_side(self, ctx, market):
        for p in ctx.positions:
            mkt = p.get("market") if isinstance(p, dict) else getattr(p, "market", None)
            if mkt != market:
                continue
            side = p.get("side") if isinstance(p, dict) else getattr(p, "side", None)
            side = str(side).lower()
            return 1 if "long" in side else -1
        return 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        if len(history) < self.trend_lb + 1:
            return Signal.HOLD

        # 336h trend sign (history[-1] is the current candle).
        trend = history[-1].close - history[-1 - self.trend_lb].close
        trend = (trend > 0) - (trend < 0)
        if trend == 0:
            return Signal.HOLD

        rates = ctx.get_funding_rates(candle.market, lookback=self.fund_span)
        if not rates or len(rates) < self.fund_span:
            return Signal.HOLD
        fund_mean = sum(r for _, r in rates) / len(rates)
        # Side that COLLECTS funding: short when funding > 0, long when < 0.
        collect = (fund_mean < 0) - (fund_mean > 0)

        target = trend if collect == trend else 0

        cur = self._current_side(ctx, candle.market)
        if target == cur:
            return Signal.HOLD

        if cur != 0:
            ctx.close_position(candle.market)
        if target != 0:
            size = (ctx.account.cash * self.alloc) / candle.close
            if size > 0:
                ctx.market_order(candle.market, Side.LONG if target > 0 else Side.SHORT, size)
        return Signal.HOLD
