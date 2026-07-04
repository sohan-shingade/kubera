"""Single-name weekly-calendar long/short on a liquid HL alt (SUI-PERP).

SUI-PERP is held LONG through Thursday (UTC) and SHORT through Friday (UTC),
flat the rest of the week. The edge is a recurring weekly de-grossing /
re-grossing CALENDAR flow, not a directional view.

Mechanism / participants / frictions: the marginal flow setting late-week price
in crypto perps is operational, not opinionated. TradFi-linked and CME-basis
desks re-gross risk into the back half of the trading week (Thursday) as the
weekly risk-committee clock resets and basis carry is put back on, then de-gross
ahead of the weekend gap-risk window on Friday (CME closes the weekend; perp
desks cut gross to avoid carrying an un-hedgeable weekend gap). Retail perp
leverage also crowds into the weekend — funding-payer positioning peaks Friday
and partially mean-reverts. Each is a small recurring mandate-driven flow (a few
bps/hour). The desks that would arb it away are capacity-constrained on a single
alt name (thin borrow, lumpy float) and the per-name signal sits below the cost
floor of a dedicated single-name arb, so the effect survives.

Why it persists: behavioral / structural calendar stickiness. The weekly
de-grossing/re-grossing is an operational mandate (weekend gap risk, weekly risk
budgeting), not a discretionary alpha bet, so price-takers do not compete it
away. Direction is decided purely from candle.ts (day-of-week), so the strategy
is fully deterministic and bit-reproducible across bridge re-runs.

Deployment ~29% (long Thu, short Fri); turnover bounded by two flatten/re-open
events per week.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SuiWeeklyCalLS(Strategy):
    """SUI-PERP: long day-of-week `long_dow`, short `short_dow`, flat otherwise."""

    MARKET = "SUI-PERP"

    def __init__(
        self,
        long_dow: int = 3,        # 0=Mon .. 6=Sun. Thursday=3 long.
        short_dow: int = 4,       # Friday=4 short.
        extra_long_dow: int = -1,  # optional 2nd long day (-1 = none).
        hour_offset: int = 12,     # day-boundary UTC offset in hours.
        exposure: float = 0.3,   # fraction of equity deployed per leg.
    ):
        self.long_dow = long_dow
        self.short_dow = short_dow
        self.extra_long_dow = extra_long_dow
        self.hour_offset = hour_offset
        self.exposure = exposure
        self._cur = 0.0  # signed current target: +1 long, -1 short, 0 flat

    @property
    def name(self) -> str:
        parts = f"L{self.long_dow}"
        if self.extra_long_dow >= 0:
            parts += f"+{self.extra_long_dow}"
        parts += f"/S{self.short_dow}"
        off = f",h{self.hour_offset}" if self.hour_offset else ""
        return f"SuiWeeklyCalLS({parts}{off})"

    def reset(self) -> None:
        self._cur = 0.0

    def _dow(self, ts: int) -> int:
        shifted = ts - self.hour_offset * 3600
        return ((shifted // 86400) + 4) % 7  # 0=Mon

    def _target_for_dow(self, dow: int) -> float:
        if dow == self.long_dow:
            return 1.0
        if self.extra_long_dow >= 0 and dow == self.extra_long_dow:
            return 1.0
        if dow == self.short_dow:
            return -1.0
        return 0.0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        target = self._target_for_dow(self._dow(candle.ts))
        if target == self._cur:
            return Signal.HOLD

        # Flatten any existing position first (handles flip and -> flat).
        if self._cur != 0.0:
            ctx.close_position(self.MARKET)
        self._cur = target
        if target == 0.0:
            return Signal.HOLD

        eq = ctx.account.equity
        price = candle.close
        if eq <= 0 or price <= 0:
            return Signal.HOLD
        size = (eq * self.exposure) / price
        if size <= 0:
            return Signal.HOLD
        side = Side.LONG if target > 0 else Side.SHORT
        ctx.market_order(self.MARKET, side, size)
        return Signal.HOLD
