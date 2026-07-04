"""Alt-basket weekend calendar long/short.

Across an 11-name alt-perp basket, Saturday (UTC) returns are positive and
Sunday returns negative, stable across IS and OOS halves. Weekend balance-sheet
withdrawal by TradFi-linked desks leaves retail perp order-flow (leverage-long
into Saturday) un-absorbed; the long crowds and de-risks into Monday on Sunday.
Long the equal-weight basket every Saturday, short it every Sunday, flat the
rest of the week. Day-of-week is derived from the epoch so the construct is
identical under hourly re-runs (no datetime dependency).
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltWeekendCalendar(Strategy):
    """Long basket Saturday / short basket Sunday (UTC), equal-weight."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "XRP-PERP",
    ]

    def __init__(
        self,
        gross_frac: float = 0.50,
        long_saturday: bool = True,
        short_sunday: bool = False,
    ):
        self.gross_frac = gross_frac
        self.long_saturday = long_saturday
        self.short_sunday = short_sunday
        self._last_day: Optional[int] = None

    @property
    def name(self) -> str:
        legs = ("L" if self.long_saturday else "") + ("S" if self.short_sunday else "")
        return f"AltWeekendCalendar(SatL/SunS,{legs},g{self.gross_frac:.2f})"

    def reset(self) -> None:
        self._last_day = None

    @staticmethod
    def _weekday(ts: int) -> int:
        """UTC weekday, Mon=0..Sun=6. Unix epoch (1970-01-01) was a Thursday=3."""
        return (ts // 86400 + 3) % 7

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
        day = ts // 86400
        # Rebalance once per UTC day, at the first candle of the day.
        if self._last_day is not None and day == self._last_day:
            return Signal.HOLD
        self._last_day = day

        wd = self._weekday(ts)
        if wd == 5 and self.long_saturday:
            target = Side.LONG
        elif wd == 6 and self.short_sunday:
            target = Side.SHORT
        else:
            target = None

        # Close anything that doesn't match today's target side.
        for pos in list(ctx.positions):
            if target is None or pos.side != target:
                ctx.close_position(pos.market)

        if target is None:
            return Signal.HOLD

        held = {pos.market for pos in ctx.positions if pos.side == target}
        avail = []
        prices = {}
        for m in self.MARKETS:
            p = self._latest_price(ctx, m)
            if p is not None and p > 0:
                avail.append(m)
                prices[m] = p
        if not avail:
            return Signal.HOLD

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / len(avail)
        if leg_notional <= 0:
            return Signal.HOLD
        for m in avail:
            if m in held:
                continue
            ctx.market_order(m, target, leg_notional / prices[m])

        return Signal.HOLD
