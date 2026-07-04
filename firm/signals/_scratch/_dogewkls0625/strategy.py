"""DOGE weekly day-of-week long/short calendar (always-deployed, beta-neutral over the week).

Hypothesis: DOGE-PERP flows are dominated by a retail/attention cohort whose
participation follows a weekly rhythm. Mid-week (Wed) sees the strongest net
buying as US retail re-engages after the weekend lull and payroll/discretionary
cash arrives; Thursday is the weakest as that cohort de-risks ahead of weekend
illiquidity and CME-adjacent positioning rolls off. The effect is a positioning
calendar, not a directional bet: we go long on the historically-strong weekdays
(Mon/Wed/Fri/Sat) and short on the historically-weak ones (Tue/Thu/Sun), so the
strategy holds roughly balanced long and short days each week and carries no
structural net-long beta. That balance is the point — every *directional* DOGE
edge has flipped across the 2024-bull / 2025-bear regime boundary, but a
weekday long/short spread survives because it nets out the trend.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class DogeWeeklyLongShort(Strategy):
    """Long Mon/Wed/Fri/Sat, short Tue/Thu/Sun on DOGE-PERP. Rebalances at UTC day boundaries."""

    # weekday(): Mon=0 ... Sun=6
    LONG_DAYS = frozenset({0, 2, 4, 5})   # Mon, Wed, Fri, Sat
    SHORT_DAYS = frozenset({1, 3, 6})     # Tue, Thu, Sun

    def __init__(self, notional: float = 5000.0):
        self.notional = notional

    @property
    def name(self) -> str:
        return "DogeWeeklyLongShort(L:Mon/Wed/Fri/Sat,S:Tue/Thu/Sun)"

    def reset(self) -> None:
        pass

    def _desired_side(self, ts: int) -> Side:
        # UTC weekday from epoch seconds; no datetime import needed.
        weekday = ((ts // 86400) + 3) % 7  # 1970-01-01 was a Thursday (=3)
        return Side.LONG if weekday in self.LONG_DAYS else Side.SHORT

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD

        want = self._desired_side(candle.ts)
        positions = ctx.positions

        cur_side = None
        if positions:
            p = positions[0]
            cur_side = p.get("side") if isinstance(p, dict) else getattr(p, "side", None)
            cur_side = Side.LONG if str(cur_side).endswith("long") else Side.SHORT

        if cur_side == want:
            return Signal.HOLD

        # Side change (or first entry): close any open position, open the desired one.
        if positions:
            ctx.close_position(candle.market)
        size = self.notional / candle.close
        if size > 0:
            ctx.market_order(candle.market, want, size)
        return Signal.HOLD
