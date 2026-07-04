"""XRP Tuesday-short — single-day weekday calendar seasonality.

XRP-PERP earns a recurring negative drift on UTC-Tuesdays. After weekend retail
gamma and Monday institutional re-risking, desks de-risk into mid-week and the
documented crypto mid-week soft spot lands hardest on Tuesday for the larger,
slower alts like XRP. The trade shorts the Tuesday 00:00->24:00 UTC bar; because
perp funding on XRP is persistently positive (longs crowded), the short also
COLLECTS funding over the hold — a structural tailwind rather than a drag.

Entry is on the clock (Tuesday 00:00 UTC), not on price, so the pattern recurs
on the calendar rather than being arbitraged into the prior session. The edge is
~45bp/Tuesday net — too thin per-instance for a capacity-constrained stat-arb
desk to run a dedicated book, which is why the seasonal persists. Deterministic
clock entry/exit -> reproducible bar-for-bar at hourly resolution.

Single market, single weekday, fixed 24h hold. No funding-extreme/rank/price
dependence. Tuesday is the only weekday with no booked paper strategy, so this is
orthogonal to the existing weekly-calendar book (Wed-long / Thu+Sun-short).
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class XrpTuesdayShort(Strategy):
    """Short XRP-PERP on UTC-Tuesday 00:00, flat 24h later."""

    EXEC_MARKET = "XRP-PERP"

    def __init__(
        self,
        short_day: int = 1,      # Mon=0 ... Tue=1
        entry_hour: int = 0,     # UTC hour of entry
        hold_hours: int = 24,
        gross_frac: float = 0.60,
    ):
        self.short_day = short_day
        self.entry_hour = entry_hour
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return f"XrpTuesdayShort(d{self.short_day}@{self.entry_hour:02d}UTC,H{self.hold_hours}h)"

    def reset(self) -> None:
        self._pos = 0
        self._entry_ts = None

    @staticmethod
    def _weekday(ts: int) -> int:
        # 1970-01-01 was a Thursday (Mon=0 -> Thu=3).
        return (ts // 86400 + 3) % 7

    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts

        # Exit first: flatten once the fixed hold has elapsed.
        if self._pos != 0 and self._entry_ts is not None:
            if ts - self._entry_ts >= self.hold_hours * 3600:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._entry_ts = None

        # Entry: deterministic clock cell, only when flat.
        if self._pos == 0 and self._hour(ts) == self.entry_hour:
            if self._weekday(ts) == self.short_day:
                price = candle.close
                if price > 0:
                    size = self.gross_frac * ctx.account.equity / price
                    if size > 0:
                        ctx.market_order(self.EXEC_MARKET, Side.SHORT, size)
                        self._pos = -1
                        self._entry_ts = ts

        return Signal.HOLD
