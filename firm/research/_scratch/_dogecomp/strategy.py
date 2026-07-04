"""DOGE volatility-compression breakout.

Daily true-range compression (bottom tercile of trailing 30 days) precedes a
directional expansion on DOGE-PERP. On a compressed day we take the prevailing
20-day trend direction and hold for H days. Mechanism: shallow, retail-dominated
DOGE order books expand violently when a directional shock hits thin resting
liquidity after a low-information consolidation, and momentum persists.

Hourly-native: the bridge feeds hourly candles, so we aggregate to UTC days
internally and act once per completed day. This keeps the result identical
whether the reviewer runs hourly (default) or daily.
"""

from collections import deque
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class DogeVolCompressionBreakout(Strategy):
    """Trend-direction entry gated by daily volatility compression, on DOGE-PERP."""

    EXEC_MARKET = "DOGE-PERP"

    def __init__(
        self,
        rng_window: int = 30,   # trailing days for the range-quantile
        q: float = 0.3,         # compressed if today's TR <= q-quantile of window
        trend_lb: int = 20,     # days for trend-direction
        hold_days: int = 10,    # days to hold after a trigger
        gross_frac: float = 1.0,
    ):
        self.rng_window = rng_window
        self.q = q
        self.trend_lb = trend_lb
        self.hold_days = hold_days
        self.gross_frac = gross_frac
        self._reset_state()

    def _reset_state(self) -> None:
        self._cur_day: Optional[int] = None
        self._d_hi: float = 0.0
        self._d_lo: float = 0.0
        self._d_close: float = 0.0
        self._tr_hist: deque = deque()     # daily true-range/close
        self._close_hist: deque = deque()  # daily closes
        self._days_since_trigger: Optional[int] = None
        self._trigger_dir: int = 0
        self._pos: int = 0

    @property
    def name(self) -> str:
        return (
            f"DogeVolCompressionBreakout(rng{self.rng_window}d,q{self.q:g},"
            f"trend{self.trend_lb}d,H{self.hold_days}d)"
        )

    def reset(self) -> None:
        self._reset_state()

    def _quantile(self, sorted_vals: List[float], qq: float) -> float:
        if not sorted_vals:
            return 0.0
        n = len(sorted_vals)
        pos = qq * (n - 1)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        frac = pos - lo
        return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac

    def _on_day_close(self) -> int:
        """Called once per completed UTC day. Returns desired position (-1/0/1)."""
        tr = (self._d_hi - self._d_lo) / self._d_close if self._d_close > 0 else 0.0
        self._tr_hist.append(tr)
        self._close_hist.append(self._d_close)
        if len(self._tr_hist) > self.rng_window + 1:
            self._tr_hist.popleft()
        if len(self._close_hist) > self.trend_lb + 1:
            self._close_hist.popleft()

        # advance the hold clock
        if self._days_since_trigger is not None:
            self._days_since_trigger += 1
            if self._days_since_trigger >= self.hold_days:
                self._days_since_trigger = None
                self._trigger_dir = 0

        if len(self._tr_hist) <= self.rng_window or len(self._close_hist) <= self.trend_lb:
            return self._desired()

        window = sorted(list(self._tr_hist)[-(self.rng_window + 1):-1])  # trailing, excl. today
        thr = self._quantile(window, self.q)
        if tr <= thr:
            ref = self._close_hist[-(self.trend_lb + 1)]
            d = 1 if self._d_close > ref else (-1 if self._d_close < ref else 0)
            if d != 0:
                self._trigger_dir = d
                self._days_since_trigger = 0
        return self._desired()

    def _desired(self) -> int:
        if self._days_since_trigger is None:
            return 0
        return self._trigger_dir

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = candle.ts // 86400

        if self._cur_day is None:
            self._cur_day = day
            self._d_hi = candle.high
            self._d_lo = candle.low
            self._d_close = candle.close
            return Signal.HOLD

        if day == self._cur_day:
            if candle.high > self._d_hi:
                self._d_hi = candle.high
            if candle.low < self._d_lo:
                self._d_lo = candle.low
            self._d_close = candle.close
            return Signal.HOLD

        # New day: finalize the just-completed day and (re)position.
        desired = self._on_day_close()
        # start the new day's accumulator with the current bar
        self._cur_day = day
        self._d_hi = candle.high
        self._d_lo = candle.low
        self._d_close = candle.close

        if desired == self._pos:
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
        if desired != 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    side = Side.LONG if desired > 0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = desired
        return Signal.HOLD
