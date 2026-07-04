"""BTC downside-risk LEVEL regime timing (daily).

Distinct from a variance-*composition* signal: this trades the trailing
*magnitude* of downside realized semivolatility. When the level of recent
downside semivol is high (large down-days clustering = active de-leveraging /
liquidation flow clearing levered-long inventory), forward BTC returns carry a
post-capitulation risk premium. We go long only while that downside-risk level
sits in the upper half of its own trailing distribution; flat otherwise.

Long-only, daily decisions. The gate is TRAILING-percentile (no look-ahead):
threshold is the median of the prior `pctl_lookback` days of the level series.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcDownsideRiskRegime(Strategy):
    """Long BTC-PERP while trailing downside-semivol level is above its trailing median."""

    EXEC_MARKET = "BTC-PERP"
    DAY = 86400

    def __init__(
        self,
        window: int = 21,          # trailing days for the downside-semivol level
        pctl_lookback: int = 180,  # trailing days for the percentile gate
        q: float = 0.5,            # long when level >= this trailing quantile
        gross_frac: float = 1.0,
    ):
        self.window = window
        self.pctl_lookback = pctl_lookback
        self.q = q
        self.gross_frac = gross_frac
        self._rets: deque = deque(maxlen=window)
        self._levels: deque = deque(maxlen=pctl_lookback)
        self._prev_close: Optional[float] = None
        self._last_day: Optional[int] = None
        self._pos: int = 0

    @property
    def name(self) -> str:
        return (
            f"BtcDownsideRiskRegime(W{self.window}d,"
            f"P{self.pctl_lookback}d,q{self.q:g},g{self.gross_frac:.1f})"
        )

    def reset(self) -> None:
        self._rets = deque(maxlen=self.window)
        self._levels = deque(maxlen=self.pctl_lookback)
        self._prev_close = None
        self._last_day = None
        self._pos = 0

    def _quantile(self, vals, q: float) -> float:
        s = sorted(vals)
        if not s:
            return float("nan")
        idx = q * (len(s) - 1)
        lo = int(math.floor(idx))
        hi = int(math.ceil(idx))
        if lo == hi:
            return s[lo]
        return s[lo] + (s[hi] - s[lo]) * (idx - lo)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # one decision per UTC day (defensive against duplicated bars)
        day = candle.ts // self.DAY
        if self._last_day is not None and day == self._last_day:
            return Signal.HOLD
        self._last_day = day

        close = candle.close
        if self._prev_close is None or self._prev_close <= 0 or close <= 0:
            self._prev_close = close
            return Signal.HOLD
        r = math.log(close / self._prev_close)
        self._prev_close = close
        self._rets.append(r)
        if len(self._rets) < self.window:
            return Signal.HOLD

        # trailing downside semivol LEVEL over the window
        down_sq = sum((x * x) for x in self._rets if x < 0)
        level = math.sqrt(down_sq / self.window)

        # decide using the percentile gate built from PRIOR days only,
        # then append today's level (so the gate never sees the current value)
        tgt = self._pos
        if len(self._levels) >= max(30, self.pctl_lookback // 4):
            thr = self._quantile(self._levels, self.q)
            tgt = 1 if level >= thr else 0
        self._levels.append(level)

        if tgt == self._pos:
            return Signal.HOLD
        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
        if tgt == 1:
            price = candle.close
            equity = ctx.account.equity
            if price > 0 and equity > 0:
                size = self.gross_frac * equity / price
                if size > 0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = 1
        return Signal.HOLD
