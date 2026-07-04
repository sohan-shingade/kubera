"""Alt-panel Wednesday-long / Tuesday-short weekday seasonality.

Across the liquid alt-perp panel the calendar week carries a recurring shape:
Wednesday earns a positive close-to-close premium while Tuesday is the weakest
day. Weekend perp books are thin and lightly staffed; Monday/Tuesday is when the
prior week's positioning is unwound and CTA/programmatic risk is re-set, leaving
Tuesday soft. By Wednesday — the deepest mid-week liquidity window in the
US/EU overlap — institutional and market-maker re-risking lands across the whole
alt complex, bidding the panel up. The pair (long Wednesday / short Tuesday) is
scheduled on the operating calendar, not on price, so it recurs on the clock and
the short-Tuesday leg removes most of the long-only beta, making it a
dollar-neutral-over-the-week panel calendar bet.

Tuesday is the only weekday NOT used as a leg by the firm's existing calendar
book (Wed-long/Thu-short midweek, Fri+Sat/Thu+Sun weekend, Mon weekstart), so
the short leg is structurally orthogonal to the live book.

Entries are at 00:00 UTC, fixed 24h holds, equal-dollar across the panel.
Daily weekday is derived from the bar timestamp so the construct is identical
under hourly re-runs. No ranking / no price lookback -> reproducible bar-for-bar.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltWedLongTueShort(Strategy):
    """Long the whole alt panel on Wednesday, short it on Tuesday; 24h holds."""

    MARKETS = [
        "ARB-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "XRP-PERP",
        "INJ-PERP",
        "OP-PERP",
    ]

    def __init__(
        self,
        long_day: int = 2,      # Wed (Mon=0)
        short_day: int = 1,     # Tue
        entry_hour: int = 0,    # 00:00 UTC
        hold_hours: int = 24,
        gross_frac: float = 0.60,  # total gross notional when a leg is on
    ):
        self.long_day = long_day
        self.short_day = short_day
        self.entry_hour = entry_hour
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._side: int = 0           # 0 flat / +1 long panel / -1 short panel
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltWedLongTueShort(L{self.long_day}/S{self.short_day}"
            f"@{self.entry_hour:02d}UTC,H{self.hold_hours}h,g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._side = 0
        self._entry_ts = None

    @staticmethod
    def _weekday(ts: int) -> int:
        # 1970-01-01 was a Thursday (Mon=0 ... Thu=3).
        return (ts // 86400 + 3) % 7

    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    def _flatten(self, ctx) -> None:
        for pos in list(ctx.positions):
            ctx.close_position(pos.market)
        self._side = 0
        self._entry_ts = None

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts

        # Exit first: flatten the whole panel once the fixed hold elapsed.
        if self._side != 0 and self._entry_ts is not None:
            if ts - self._entry_ts >= self.hold_hours * 3600:
                self._flatten(ctx)

        # Entry: deterministic clock cell, only when flat.
        if self._side == 0 and self._hour(ts) == self.entry_hour:
            wd = self._weekday(ts)
            side = None
            if wd == self.long_day:
                side, sign = Side.LONG, 1
            elif wd == self.short_day:
                side, sign = Side.SHORT, -1
            if side is not None:
                equity = ctx.account.equity
                leg_notional = self.gross_frac * equity / len(self.MARKETS)
                opened = 0
                for m in self.MARKETS:
                    price = self._latest_price(ctx, m)
                    if price is None or price <= 0 or leg_notional <= 0:
                        continue
                    size = leg_notional / price
                    if size > 0:
                        ctx.market_order(m, side, size)
                        opened += 1
                if opened > 0:
                    self._side = sign
                    self._entry_ts = ts

        return Signal.HOLD
