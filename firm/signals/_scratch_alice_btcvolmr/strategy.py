"""BTC oversold-reversion gated to elevated-volatility (capitulation) regimes.

Mechanism: when BTC has sold off sharply relative to its trailing 10-day mean
(close z-score < -1), levered-long inventory is being force-cleared. If this
happens while realized volatility is ALREADY elevated (rv above its trailing
median), the move is a capitulation flush, not orderly drift — taker sell
pressure overshoots fair value because liquidation engines lift the bid
indiscriminately. Patient liquidity (HLP market-makers, spot-DCA buyers) is
compensated for warehousing that inventory over the next few days. In calm
regimes the same z-score is just trend (no overshoot premium), so the vol gate
is what separates the reversion from the trend. Long-only: shorting BTC
melt-ups has no symmetric premium (no forced-buyer cohort of equal size).

Decisions are taken once per UTC day off reconstructed daily closes, so the
strategy is resolution-robust: fed hourly or daily bars it makes the same
daily calls. Venue filtered to 'pyth' for a single clean price stream.
"""

from collections import deque
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcVolGatedReversion(Strategy):
    """Long BTC oversold dips, but only in elevated-realized-vol regimes."""

    EXEC_MARKET = "BTC-PERP"

    def __init__(
        self,
        z_lb_days: int = 10,      # trailing daily closes for the z-score
        vol_lb_days: int = 20,    # trailing daily returns for realized vol
        entry_z: float = 1.0,     # go long when close z-score < -entry_z
        vol_pct: float = 33.0,    # only fire when rv >= this expanding percentile
        hold_days: int = 3,       # timed exit after hold_days
        gross_frac: float = 1.0,
    ):
        self.z_lb_days = z_lb_days
        self.vol_lb_days = vol_lb_days
        self.entry_z = entry_z
        self.vol_pct = vol_pct
        self.hold_days = hold_days
        self.gross_frac = gross_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"BtcVolGatedReversion(z{self.z_lb_days}d<-{self.entry_z:g},"
            f"rv{self.vol_lb_days}d>p{self.vol_pct:g},H{self.hold_days}d)"
        )

    def reset(self) -> None:
        self._cur_day: Optional[int] = None
        self._cur_close: Optional[float] = None
        self._daily_close: deque = deque(maxlen=self.z_lb_days)
        self._daily_ret: deque = deque(maxlen=self.vol_lb_days)
        self._prev_daily_close: Optional[float] = None
        self._rv_hist: List[float] = []
        self._pos: int = 0
        self._held: int = 0

    # --- helpers ---

    @staticmethod
    def _std(xs) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        m = sum(xs) / n
        var = sum((x - m) * (x - m) for x in xs) / n
        return var ** 0.5

    @staticmethod
    def _percentile(sorted_xs: List[float], pct: float) -> float:
        # linear-interpolation percentile on an already-sorted list (numpy default)
        n = len(sorted_xs)
        if n == 0:
            return float("inf")
        if n == 1:
            return sorted_xs[0]
        rank = (pct / 100.0) * (n - 1)
        lo = int(rank)
        hi = min(lo + 1, n - 1)
        frac = rank - lo
        return sorted_xs[lo] * (1 - frac) + sorted_xs[hi] * frac

    def _on_day_close(self, day_close: float, ctx) -> None:
        """Run the daily decision using the just-completed day's close."""
        # update daily return series (needs previous day)
        if self._prev_daily_close is not None and self._prev_daily_close > 0:
            self._daily_ret.append((day_close - self._prev_daily_close) / self._prev_daily_close)
        self._prev_daily_close = day_close
        self._daily_close.append(day_close)

        # manage open position: timed exit
        if self._pos != 0:
            self._held -= 1
            if self._held <= 0:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
            return  # one action per day; do not re-enter the same day we exit

        # warmup gates
        if len(self._daily_close) < self.z_lb_days or len(self._daily_ret) < self.vol_lb_days:
            return

        closes = list(self._daily_close)
        mean = sum(closes) / len(closes)
        sd = self._std(closes)
        if sd <= 0:
            return
        z = (day_close - mean) / sd

        rv = self._std(list(self._daily_ret))
        # expanding-window percentile of rv (causal): use history BEFORE adding today
        thr = self._percentile(sorted(self._rv_hist), self.vol_pct) if len(self._rv_hist) >= 30 else float("inf")
        self._rv_hist.append(rv)

        if z < -self.entry_z and rv >= thr:
            price = day_close
            if price > 0 and ctx is not None:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = 1
                    self._held = self.hold_days

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # single clean price stream
        if getattr(candle, "venue", "pyth") != "pyth":
            return Signal.HOLD

        day = candle.ts // 86400
        if self._cur_day is None:
            self._cur_day = day
            self._cur_close = candle.close
            return Signal.HOLD

        if day == self._cur_day:
            self._cur_close = candle.close
            return Signal.HOLD

        # new day started: the previous day is complete -> act on its close
        completed_close = self._cur_close
        self._cur_day = day
        self._cur_close = candle.close
        if completed_close is not None:
            self._on_day_close(completed_close, ctx)
        return Signal.HOLD
