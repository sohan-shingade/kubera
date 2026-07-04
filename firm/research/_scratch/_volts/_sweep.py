"""BTC realized-volatility term-structure rebound premium.

When short-window realized volatility spikes far above its long-window baseline
(a backwardated vol term-structure, ratio >> 1), the market is in an acute
deleveraging shock: forced taker selling by liquidated levered longs plus
market-makers (HLP, Wintermute) widening to clear inventory drive short-horizon
realized vol up while the long-horizon baseline lags. Liquidity providers who
warehouse that flow demand a premium, paid out as positive forward drift over the
next ~24h as vol mean-reverts and the forced-seller cohort completes. Long-only;
fires on both up- and down-vol spikes (level ratio, not the downside share).
Distinct from downside-semivariance regime timing (a variance-share statistic).
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcVolTermStructure(Strategy):
    """Long BTC-PERP when short/long realized-vol ratio crosses a threshold."""

    EXEC_MARKET = "BTC-PERP"

    def __init__(
        self,
        short_window: int = 48,    # trailing hours for short realized vol
        long_window: int = 336,    # trailing hours for long realized vol baseline
        ratio_thr: float = 1.6,    # enter long when rvs/rvl > ratio_thr
        hold_hours: int = 24,      # min hold after entry, then flat
        gross_frac: float = 1.0,
    ):
        self.short_window = short_window
        self.long_window = long_window
        self.ratio_thr = ratio_thr
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._sq_s: deque = deque()
        self._sum_s = 0.0
        self._sq_l: deque = deque()
        self._sum_l = 0.0
        self._prev_close: Optional[float] = None
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcVolTermStructure(s{self.short_window}h,l{self.long_window}h,"
            f"r{self.ratio_thr:g},H{self.hold_hours}h)"
        )

    def reset(self) -> None:
        self._sq_s = deque()
        self._sum_s = 0.0
        self._sq_l = deque()
        self._sum_l = 0.0
        self._prev_close = None
        self._pos = 0
        self._entry_ts = None

    def _ratio(self, close: float) -> Optional[float]:
        if self._prev_close is None or self._prev_close <= 0 or close <= 0:
            self._prev_close = close
            return None
        r = math.log(close / self._prev_close)
        self._prev_close = close
        r2 = r * r

        self._sq_s.append(r2)
        self._sum_s += r2
        if len(self._sq_s) > self.short_window:
            self._sum_s -= self._sq_s.popleft()

        self._sq_l.append(r2)
        self._sum_l += r2
        if len(self._sq_l) > self.long_window:
            self._sum_l -= self._sq_l.popleft()

        if len(self._sq_l) < self.long_window:
            return None
        rvs = math.sqrt(self._sum_s / len(self._sq_s))
        rvl = math.sqrt(self._sum_l / len(self._sq_l))
        if rvl <= 0:
            return None
        return rvs / rvl

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ratio = self._ratio(candle.close)
        if ratio is None:
            return Signal.HOLD

        ts = candle.ts
        # exit once min-hold has elapsed
        if self._pos == 1 and self._entry_ts is not None:
            if ts - self._entry_ts >= self.hold_hours * 3600:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._entry_ts = None

        # enter on trigger when flat
        if self._pos == 0 and ratio > self.ratio_thr:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = 1
                    self._entry_ts = ts
        return Signal.HOLD
