"""SEI mid-week calendar long/short — weekday seasonality.

SEI-PERP carries the same recurring mid-week (Wednesday) bid and Thursday
give-back documented panel-wide across Pyth alt-perps and already booked on
BNB/LINK/WIF. Exchange/treasury and market-maker re-risking land mid-week
(post-weekend inventory rebuild, Monday->Wednesday institutional flow), pushing
the perp up through Wednesday's main liquidity window. By Thursday that
operational flow is done and the position mean-reverts as MMs cut inventory
ahead of thin weekend books. Both legs are scheduled on the calendar, not on
price, so the pattern recurs on the clock rather than being arbitraged into the
prior session.

Long Wednesday (00:00 UTC, 24h) and short Thursday (00:00 UTC, 24h). The
short-Thursday leg both harvests the give-back and removes most of the long-only
beta, making it a dollar-neutral-over-the-week calendar bet. Deterministic clock
entries, no funding-extreme/rank dependence -> reproducible bar-for-bar.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SeiMidWeekCal(Strategy):
    """Long SEI-PERP on long_day(s), short on short_day(s), fixed 24h holds."""

    EXEC_MARKET = "SEI-PERP"

    def __init__(
        self,
        long_days: tuple = (2,),   # Mon=0 ... Wed=2
        short_days: tuple = (3,),  # Thu=3 ; empty tuple => long-only
        entry_hour: int = 0,       # UTC hour of entry
        hold_hours: int = 24,
        gross_frac: float = 0.42,
    ):
        self.long_days = tuple(long_days)
        self.short_days = tuple(short_days)
        self.entry_hour = entry_hour
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        ld = "".join(str(d) for d in self.long_days)
        sd = "".join(str(d) for d in self.short_days) or "-"
        return f"SeiMidWeekCal(L{ld}/S{sd}@{self.entry_hour:02d}UTC,H{self.hold_hours}h)"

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
            wd = self._weekday(ts)
            side = None
            if wd in self.long_days:
                side = Side.LONG
                sign = 1
            elif wd in self.short_days:
                side = Side.SHORT
                sign = -1
            if side is not None:
                price = candle.close
                if price > 0:
                    size = self.gross_frac * ctx.account.equity / price
                    if size > 0:
                        ctx.market_order(self.EXEC_MARKET, side, size)
                        self._pos = sign
                        self._entry_ts = ts

        return Signal.HOLD
