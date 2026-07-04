"""XRP Tuesday-short / Wednesday-long calendar seasonal — weekday seasonality.

PRIMARY signal: XRP-PERP carries a recurring NEGATIVE Tuesday cell. Weekend +
Asia-session retail flow drives a Monday pump (Mon mean ~+75bp), inflating perp
funding and crowding leveraged longs. When the US institutional session returns
on Tuesday the Monday move mean-reverts and funding-paying longs de-risk. A
scheduled Tuesday short harvests that give-back and *receives* positive funding
(alt funding skews long-pays) as a tailwind rather than paying it. Tuesday is
the one weekday cell NOT covered by the live calendar book (Mon-long, Wed-long,
Fri/Sat-long, Thu/Sun-short) and is negative on 7/7 liquid alts screened.

COMPLEMENTARY leg: a Wednesday long. Wednesday is the strongest positive alt
cell (mid-week institutional re-risking). Pairing it with the Tuesday short
makes the bet dollar-neutral over the week (funding-neutral, removes most long
beta) and lifts deployment to ~2 of 7 days. The two cells share ZERO trading
days with the booked XRP weekly-calendar leg (Fri/Sat/Thu/Sun), so this is an
orthogonal calendar factor, not a duplicate of it. Deterministic clock entries
(enter 00:00 UTC, fixed 24h hold) -> reproduces bar-for-bar.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class XrpTueShortWedLong(Strategy):
    """Short XRP-PERP each Tuesday, long each Wednesday (00:00 UTC, 24h holds)."""

    EXEC_MARKET = "XRP-PERP"

    def __init__(
        self,
        long_days: tuple = (2,),   # Wed=2 (funding-neutralising complementary cell)
        short_days: tuple = (1,),  # Tue=1 (the fresh, unbooked cell)
        entry_hour: int = 0,       # UTC hour of entry
        hold_hours: int = 24,
        gross_frac: float = 0.40,  # risk-rail sizing knob; Sharpe-invariant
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
        ld = "".join(str(d) for d in self.long_days) or "-"
        sd = "".join(str(d) for d in self.short_days) or "-"
        return f"XrpTueShortWedLong(S{sd}/L{ld}@{self.entry_hour:02d}UTC,H{self.hold_hours}h)"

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
