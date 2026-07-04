"""ETH daily close-location-value (CLV) reversion — long-only liquidity-provision premium.

Hypothesis: an ETH-PERP daily bar whose close is pinned near the LOW of its
high-low range (low CLV) reflects impatient/forced taker selling that overshoots
the session low; passive spot-DCA bids and Hyperliquid HLP market-makers refill
the book, so price reverts. We go LONG after a low-CLV day and stay long until a
high-CLV day (late chasing into the close) signals demand is exhausted.

This is a pre-registered transfer of the APPROVED BTC strategy
(sig_btcclvrev613, BtcCloseLocationReversion) to ETH-PERP. Same mechanism, same
frozen thresholds (enter 0.25 / exit 0.75). The premium is a microstructure-of-
the-close effect that should exist on any deep perp where the close auction
equivalent draws impatient takers — ETH is the second-deepest perp, so it is the
natural next venue.

State machine, long-only (no shorts): the engine's v1 Signal adapter opens a
full-NAV long on BUY and flattens on SELL. We hold continuously between an entry
and the next exit, so turnover stays low (~100x/yr).

Resolution-agnostic: we aggregate whatever candles we are fed into UTC daily
bars internally. The decision is made on the first bar of each new UTC day from
the *completed* prior day's CLV, then held for the day. A re-run at the bridge's
default hourly resolution reproduces the daily-resolution result.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal

_DAY_S = 86400


class EthCloseLocationReversion(Strategy):
    """Long ETH after a low close-location-value day; exit after a high-CLV day."""

    def __init__(self, enter: float = 0.25, exit: float = 0.75):
        self.enter = enter
        self.exit = exit
        self.reset()

    @property
    def name(self) -> str:
        return f"EthCloseLocationReversion(enter{self.enter},exit{self.exit})"

    def reset(self) -> None:
        # Called at backtest start and between walk-forward folds.
        self._cur_day: Optional[int] = None
        self._h: float = 0.0
        self._l: float = 0.0
        self._c: float = 0.0
        self._state: int = 0  # 0 = flat, 1 = long

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        day = int(candle.ts // _DAY_S)

        # First candle ever: open the first day's bucket.
        if self._cur_day is None:
            self._cur_day = day
            self._h, self._l, self._c = candle.high, candle.low, candle.close
            return Signal.HOLD

        # Still inside the current UTC day: accumulate the bar into the bucket.
        if day == self._cur_day:
            if candle.high > self._h:
                self._h = candle.high
            if candle.low < self._l:
                self._l = candle.low
            self._c = candle.close
            return Signal.HOLD

        # New UTC day -> finalize the completed prior day and decide.
        rng = self._h - self._l
        clv = (self._c - self._l) / rng if rng > 0 else 0.5

        sig = Signal.HOLD
        if self._state == 0 and clv < self.enter:
            self._state = 1
            sig = Signal.BUY
        elif self._state == 1 and clv > self.exit:
            self._state = 0
            sig = Signal.SELL

        # Open the new day's bucket.
        self._cur_day = day
        self._h, self._l, self._c = candle.high, candle.low, candle.close
        return sig
