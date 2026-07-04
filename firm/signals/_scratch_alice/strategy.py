"""ETH mid-week institutional bid — calendar seasonality.

ETH perp carries a recurring mid-week (Wed) bid: US/EU desks and ETP issuers
that hedge or roll mid-week add directional demand into Wednesday's main
liquidity window (12:00 UTC), and that flow is sticky enough to push ETH up
over the following ~12h before it dissipates. The friction is operational —
desks schedule flow on a weekly calendar, not on price — so the bid recurs on
the clock rather than being arbitraged into the prior session. Long-only,
deterministic clock entry, fixed short hold; no funding-extreme or rank
dependence, so fills are reproducible bar-for-bar on the bridge.

The hold is deliberately short (12h, not 24/36h): the bid dissipates by the
US close and holding into Thursday/Friday gives back the move (36h hold flips
the full-window Sharpe negative). 12h is the both-halves-consistent cell.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthMidWeekBid(Strategy):
    """Long ETH-PERP at Wed 12:00 UTC, hold a fixed number of hours, then flat."""

    EXEC_MARKET = "ETH-PERP"

    def __init__(
        self,
        entry_weekday: int = 2,    # Monday=0 ... Wednesday=2
        entry_hour: int = 12,      # UTC hour of entry
        hold_hours: int = 12,      # bars to hold before flattening
        gross_frac: float = 1.0,
    ):
        self.entry_weekday = entry_weekday
        self.entry_hour = entry_hour
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"EthMidWeekBid(W{self.entry_weekday}@{self.entry_hour:02d}UTC,"
            f"H{self.hold_hours}h)"
        )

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
        if (
            self._pos == 0
            and self._weekday(ts) == self.entry_weekday
            and self._hour(ts) == self.entry_hour
        ):
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = 1
                    self._entry_ts = ts

        return Signal.HOLD
