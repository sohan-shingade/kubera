"""BTC realized return-skewness reversion.

Strongly negative trailing skewness of hourly log-returns marks liquidation-driven
de-leveraging (a few large down-spikes clearing levered-long inventory at a discount);
capacity-constrained liquidity absorbers earn the post-cascade drift back (long). Strongly
positive skewness marks retail lottery-seeking melt-ups that over-extend positioning and
mean-revert (short). Signed 3rd moment — distinct from downside-variance share.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcSkewReversion(Strategy):
    """Long negative-skew (post-capitulation) regimes, short positive-skew melt-ups, BTC-PERP."""

    EXEC_MARKET = "BTC-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        window: int = 168,         # trailing hours for the skewness estimate
        thr: float = 0.5,          # long when skew < -thr, short when skew > +thr
        long_only: bool = False,
        gross_frac: float = 1.0,
    ):
        self.window = window
        self.thr = thr
        self.long_only = long_only
        self.gross_frac = gross_frac
        self._r: deque = deque()       # trailing log-returns
        self._prev_close: Optional[float] = None
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return f"BtcSkewReversion(W{self.window}h,thr{self.thr:g},{leg},g{self.gross_frac:.1f})"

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
        mean = sum(self._r) / n
        m2 = 0.0
        m3 = 0.0
        for x in self._r:
            d = x - mean
            m2 += d * d
            m3 += d * d * d
        m2 /= n
        m3 /= n
        sd = m2 ** 0.5
        if sd <= 0:
            return None
        return m3 / (sd * sd * sd)

    def _target_pos(self, skew: float) -> int:
        tgt = 1 if skew < -self.thr else (-1 if skew > self.thr else 0)
        if self.long_only and tgt < 0:
            tgt = 0
        return tgt

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        skew = self._skew(candle.close)
        if skew is None:
            return Signal.HOLD
        tgt = self._target_pos(skew)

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
        if tgt != 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    side = Side.LONG if tgt > 0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = tgt
                    self._entry_ts = ts
        return Signal.HOLD
