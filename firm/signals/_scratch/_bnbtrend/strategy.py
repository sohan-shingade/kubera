"""BNB time-series trend, long-only, daily horizon.

BNB is the Binance exchange token: quarterly auto-burns plus BNB-Chain gas
demand give it a structural deflationary bid and the lowest perp funding of
the alt panel (~5%/yr vs 17-32% for BTC/ETH/WIF/DOGE). Retail leverage and
lottery flow crowds the high-beta, high-funding alts, leaving BNB's slow
supply-driven uptrend under-exploited and cheap to hold long. We trend-follow
the long side only: enter while BNB is above its trailing entry-horizon level,
exit on a faster trailing horizon. The short side is deliberately omitted —
there is no symmetric downtrend persistence (burns/buyback defend the
downside) and shorting would forgo the low-funding carry edge.

A slow entry horizon picks up established uptrends; a faster exit horizon
flattens quickly when the trend breaks, which both caps drawdown and lifts
turnover into the firm's target band. A fixed deployment fraction (<1) sets
the risk budget; idle equity sits in cash.

Daily signal is aggregated internally from the hourly candle feed, so the
strategy reproduces identically whether the bridge runs hourly or daily.
"""

from collections import deque
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BnbTrendLong(Strategy):
    """Long BNB-PERP above its trailing entry-day level; exit below the faster exit-day level."""

    EXEC_MARKET = "BNB-PERP"
    DAY = 86400

    def __init__(
        self,
        entry_days: int = 30,       # trailing daily horizon to go long
        exit_days: int = 10,        # faster trailing horizon to flatten
        gross_frac: float = 0.45,   # fraction of equity deployed when long
    ):
        self.entry_days = entry_days
        self.exit_days = exit_days
        self.gross_frac = gross_frac
        self._closes: deque = deque()
        self._cur_day: Optional[int] = None
        self._day_close: Optional[float] = None
        self._pos: int = 0

    @property
    def name(self) -> str:
        return (
            f"BnbTrendLong(in{self.entry_days}d,out{self.exit_days}d,"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._closes = deque()
        self._cur_day = None
        self._day_close = None
        self._pos = 0

    def _commit_day(self, close: float) -> None:
        self._closes.append(close)
        keep = max(self.entry_days, self.exit_days) + 1
        while len(self._closes) > keep:
            self._closes.popleft()

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        day = candle.ts // self.DAY
        committed = False
        if self._cur_day is None:
            self._cur_day = day
        elif day != self._cur_day:
            if self._day_close is not None:
                self._commit_day(self._day_close)
                committed = True
            self._cur_day = day
        self._day_close = candle.close

        if not committed:
            return Signal.HOLD
        if len(self._closes) <= max(self.entry_days, self.exit_days):
            return Signal.HOLD

        last = self._closes[-1]
        up_entry = last > self._closes[-(self.entry_days + 1)]
        up_exit = last > self._closes[-(self.exit_days + 1)]
        price = candle.close

        if self._pos == 0:
            if up_entry and price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = 1
        else:
            if not up_exit:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
        return Signal.HOLD
