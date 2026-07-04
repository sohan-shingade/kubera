"""Equal-weight alt-basket weekly-calendar long/short.

Harvests an intra-week seasonal drift driven by the weekly options-expiry +
weekend-liquidity cycle. Long an equal-weight 10-alt perp basket on Fri+Sat
(post-expiry gamma-unwind and pre-weekend short-covering bid), short it on
Thu+Sun (de-risk into Fri expiry; weekend order-book thinness + Monday-gap
anticipation). Flat Mon-Tue-Wed (the Mon/Wed long cells are firm-booked).

Deterministic clock rule: the position depends only on the UTC weekday, never on
price or rank, so it reproduces bit-identically under hourly re-runs. The basket
averages 10 idiosyncratic streams, cancelling name-specific noise and leaving the
common calendar component -- which lowers drawdown vs any single-name version.
Funding-neutral by construction: 2 long days + 2 short days per week.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltWeeklyCalendarBasket(Strategy):
    """Long {Fri,Sat} / short {Thu,Sun} an equal-weight alt-perp basket."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SUI-PERP",
        "XRP-PERP",
        "TIA-PERP",
        "SEI-PERP",
    ]

    # UTC weekday codes: Mon=0 .. Sun=6  via (ts//86400 + 3) % 7
    LONG_DAYS = frozenset({4, 5})   # Fri, Sat
    SHORT_DAYS = frozenset({3, 6})  # Thu, Sun

    def __init__(self, gross_frac: float = 0.60):
        self.gross_frac = gross_frac
        self._last_rebalance_day: Optional[int] = None

    @property
    def name(self) -> str:
        return f"AltWeeklyCalendarBasket(L{{Fri,Sat}}/S{{Thu,Sun}},N10,g{self.gross_frac:.2f})"

    def reset(self) -> None:
        self._last_rebalance_day = None

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        ts = candle.ts
        hour = (ts // 3600) % 24
        if hour != 0:  # rebalance once per day at 00:00 UTC
            return Signal.HOLD

        day = ts // 86400
        if self._last_rebalance_day == day:
            return Signal.HOLD
        self._last_rebalance_day = day

        weekday = (day + 3) % 7
        if weekday in self.LONG_DAYS:
            target = Side.LONG
        elif weekday in self.SHORT_DAYS:
            target = Side.SHORT
        else:
            target = None  # flat Mon/Tue/Wed

        # Close any position whose side != target (covers the flat case too).
        held = {}
        for pos in list(ctx.positions):
            if target is None or pos.side != target:
                ctx.close_position(pos.market)
            else:
                held[pos.market] = pos.side

        if target is None:
            return Signal.HOLD

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / len(self.MARKETS)
        if leg_notional <= 0:
            return Signal.HOLD

        for m in self.MARKETS:
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0:
                continue
            ctx.market_order(m, target, leg_notional / price)

        return Signal.HOLD
