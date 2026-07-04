"""Alt weekly-seasonality basket — fixed calendar long/short, equal-weight.

This is the diversified, dollar-neutral expression of the single-name weekly
calendar edge already booked by the firm (DogeWeeklyCalendar / XrpWeeklyCalendar
/ TiaWeeklyCalendar). Instead of trading one alt, it runs the SAME fixed weekly
clock across a 7-name liquid-alt basket: long every name Fri+Sat, short every
name Thu+Sun, flat Mon-Wed.

The drift is operational, not informational. Weekly options (Deribit / major CEX)
settle Friday 08:00 UTC; into expiry on Thursday short-gamma dealers de-risk and
mandate desks de-gross ahead of the weekend, pressuring spot. Once the expiry
clamp releases on Friday the gamma hedge unwinds and pre-weekend short-covering
bids price up through Friday and Saturday. Weekend order-book thinness plus
Monday-gap anticipation drags Sunday. Every leg is scheduled by settlement and
staffing calendars, not by the perp price, so the flow recurs on the clock; a
desk cannot pull its Friday roll into Tuesday without warehousing the weekend
basis risk it is shedding (capacity-limited).

Basket = the EXACT 7 names that replicated both-halves-positive in the dogewkcal
cross-market scan (XRP/SUI/TIA/OP/INJ/SEI/DOGE) — no composition search.
Diversifying single-name idiosyncratic vol lowers the drawdown the single-name
version paid, so the same rule deploys under the ~20% rail. The rule is a
deterministic calendar clock — all names take the same side each day, there is no
rank or price input — so fills reproduce bar-for-bar on the bridge.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltWeeklyCalendarBasket(Strategy):
    """Equal-weight alt basket: long all Fri+Sat, short all Thu+Sun, flat Mon-Wed."""

    # Mechanism-defined replication set (NOT optimized): the 7 names that were
    # both-halves-positive in the dogewkcal cross-market day-of-week scan.
    MARKETS = [
        "XRP-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "OP-PERP",
        "INJ-PERP",
        "SEI-PERP",
        "DOGE-PERP",
    ]

    # weekday: Mon=0 ... Sun=6
    LONG_DAYS = frozenset({4, 5})   # Fri, Sat
    SHORT_DAYS = frozenset({3, 6})  # Thu, Sun

    def __init__(self, entry_hour: int = 0, gross_frac: float = 0.60):
        self.entry_hour = entry_hour
        self.gross_frac = gross_frac  # total book notional; split equally per name
        self._pos: int = 0            # current basket side: -1 short, 0 flat, +1 long

    @property
    def name(self) -> str:
        return (
            f"AltWeeklyCalendarBasket(N={len(self.MARKETS)};L=Fri,Sat;S=Thu,Sun;"
            f"@{self.entry_hour:02d}UTC,gf{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._pos = 0

    @staticmethod
    def _weekday(ts: int) -> int:
        # 1970-01-01 was a Thursday (Mon=0 -> Thu=3).
        return (ts // 86400 + 3) % 7

    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24

    def _desired(self, ts: int) -> int:
        wd = self._weekday(ts)
        if wd in self.LONG_DAYS:
            return 1
        if wd in self.SHORT_DAYS:
            return -1
        return 0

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

        # Rebalance once per day at the entry hour.
        if self._hour(ts) != self.entry_hour:
            return Signal.HOLD

        desired = self._desired(ts)
        if desired == self._pos:
            return Signal.HOLD

        # Flatten the whole basket, then re-open on the new side.
        if self._pos != 0:
            for m in self.MARKETS:
                ctx.close_position(m)
            self._pos = 0

        if desired != 0:
            equity = ctx.account.equity
            leg_notional = self.gross_frac * equity / len(self.MARKETS)
            if leg_notional > 0:
                side = Side.LONG if desired > 0 else Side.SHORT
                for m in self.MARKETS:
                    price = self._latest_price(ctx, m)
                    if price is not None and price > 0:
                        size = leg_notional / price
                        if size > 0:
                            ctx.market_order(m, side, size)
                self._pos = desired

        return Signal.HOLD
