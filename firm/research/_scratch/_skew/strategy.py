"""BTC realized-skewness regime timing (lottery-preference premium).

Amaya, Christoffersen, Jacobs & Vasquez (2015): assets/periods with HIGH
realized skewness earn LOW subsequent returns — investors overpay for the
positive-skew "lottery" exposure (Barberis-Huang, Boyer-Mitton-Vorkink), so
right-skewed melt-ups over-extend positioning. Conversely, periods of LOW /
negative realized skewness have had the lottery demand wrung out by a realized
left-tail; the forward return then carries the skewness risk premium. We harvest
the long leg only: hold BTC when trailing realized skewness is negative, stand
flat otherwise. Distinct from the booked downside-semivariance share (a second
moment, unsigned-magnitude); realized skewness is the signed normalized third
moment and isolates lottery-demand euphoria the variance share misses.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcSkewRegime(Strategy):
    """Long BTC-PERP when trailing realized skewness is below a threshold; flat otherwise."""

    EXEC_MARKET = "BTC-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        window: int = 336,        # trailing hours for realized skewness
        thr: float = 0.0,         # long when skew < thr, flat otherwise
        gross_frac: float = 1.0,  # fraction of equity deployed when long
    ):
        self.window = window
        self.thr = thr
        self.gross_frac = gross_frac
        self._r: deque = deque()       # trailing log returns
        self._prev_close: Optional[float] = None
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return f"BtcSkewRegime(W{self.window}h,thr{self.thr:g},g{self.gross_frac:.2f})"

    def reset(self) -> None:
        self._r = deque()
        self._prev_close = None
        self._pos = 0
        self._entry_ts = None

    def _skew(self, close: float) -> Optional[float]:
        if self._prev_close is None or self._prev_close <= 0 or close <= 0:
            self._prev_close = close
            return None
        r = math.log(close / self._prev_close)
        self._prev_close = close
        self._r.append(r)
        if len(self._r) > self.window:
            self._r.popleft()
        if len(self._r) < self.window:
            return None
        n = len(self._r)
        s2 = 0.0
        s3 = 0.0
        for x in self._r:
            s2 += x * x
            s3 += x * x * x
        if s2 <= 0:
            return None
        return math.sqrt(n) * s3 / (s2 ** 1.5)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        sk = self._skew(candle.close)
        if sk is None:
            return Signal.HOLD
        tgt = 1 if sk < self.thr else 0

        ts = candle.ts
        if tgt == self._pos:
            return Signal.HOLD
        if (
            self._pos != 0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.MIN_HOLD_HOURS * 3600
        ):
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
            self._entry_ts = None
        if tgt == 1:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = 1
                    self._entry_ts = ts
        return Signal.HOLD
