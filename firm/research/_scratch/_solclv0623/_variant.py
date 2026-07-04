"""SOL daily close-location-value (CLV) reversion — long-only liquidity-provision premium.

Hypothesis: a SOL-PERP daily bar whose close is pinned near the LOW of its
high-low range (low CLV) reflects impatient/forced taker selling (cascading
leveraged-long liquidations on Hyperliquid + panic spot selling) that overshoots
the session low. Passive spot-DCA bids and Hyperliquid HLP market-makers refill
the book over the following day(s), so price reverts. Go LONG after a low-CLV
day; stay long until a high-CLV day (late chasing into the close) signals the
demand impulse is exhausted, then flatten.

State machine, long-only: the engine's v1 Signal adapter opens a full-NAV long
on BUY and flattens on SELL. We hold continuously between an entry and the next
exit, so deployment is high and turnover stays ~100x/yr.

Resolution-agnostic: we aggregate whatever candles we are fed into UTC daily
bars internally. The decision is made on the first bar of each new UTC day from
the *completed* prior day's CLV, then held. A re-run at the bridge's default
hourly resolution reproduces the daily-resolution result bit-for-bit (no
look-ahead: the prior day is fully closed before we act).
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal

_DAY_S = 86400


class SolCloseLocationReversion(Strategy):
    """Long SOL after a low close-location-value day; exit after a high-CLV day."""

    def __init__(self, enter: float = 0.25, exit: float = 0.75):
        self.enter = enter
        self.exit = exit
        self.reset()

    @property
    def name(self) -> str:
        return f"SolCloseLocationReversion(enter{self.enter},exit{self.exit})"

    def reset(self) -> None:
        self._cur_day: Optional[int] = None
        self._h: float = 0.0
        self._l: float = 0.0
        self._c: float = 0.0
        self._state: int = 0  # 0 = flat, 1 = long

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        day = int(candle.ts // _DAY_S)

        if self._cur_day is None:
            self._cur_day = day
            self._h, self._l, self._c = candle.high, candle.low, candle.close
            return Signal.HOLD

        if day == self._cur_day:
            if candle.high > self._h:
                self._h = candle.high
            if candle.low < self._l:
                self._l = candle.low
            self._c = candle.close
            return Signal.HOLD

        rng = self._h - self._l
        clv = (self._c - self._l) / rng if rng > 0 else 0.5

        sig = Signal.HOLD
        if self._state == 0 and clv < self.enter:
            self._state = 1
            sig = Signal.BUY
        elif self._state == 1 and clv > self.exit:
            self._state = 0
            sig = Signal.SELL

        self._cur_day = day
        self._h, self._l, self._c = candle.high, candle.low, candle.close
        return sig
