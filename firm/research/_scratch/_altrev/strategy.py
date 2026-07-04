"""Short-horizon overreaction reversal on a liquid mid-cap alt perp (both legs).

Hypothesis: a 3-day cumulative price move in a mid-cap alt that is large
relative to its own trailing 90-day distribution (|z| > 1.5) is predominantly
liquidation/retail-flow driven, not information. The mid-cap alt perp has
thinner dedicated arbitrage capital than BTC/ETH, so the limits-to-arbitrage
are real: the move overshoots and mean-reverts over the following ~3 days as
forced flow completes and passive bids/asks re-supply liquidity. We fade the
move on BOTH legs -- short after a sharp up-spike, long after a sharp down-
spike -- holding a fixed 3 calendar days, vol-scaled at entry.

Resolution-agnostic: we aggregate whatever bars we are fed into UTC daily
closes internally, so a re-run at the bridge's default hourly resolution
reproduces the daily-resolution decision. Decisions are made on the first bar
of each new UTC day from completed prior-day closes; positions are flat-or-one
(no pyramiding) and exit on a fixed bar count, so fills are deterministic.
"""

from collections import deque
from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

_DAY_S = 86400


class AltOverreactionReversal(Strategy):
    """Fade >|z| 3-day moves on a mid-cap alt; hold H days, both legs, vol-scaled."""

    EXEC_MARKET = "LINK-PERP"

    def __init__(
        self,
        n_days: int = 3,        # cumulative-return window
        z_win: int = 90,        # trailing window for the z-score (days)
        k: float = 1.5,         # entry threshold on |z|
        hold_days: int = 3,     # fixed holding period
        target_vol: float = 0.50,
        size_cap: float = 2.0,
    ):
        self.n_days = n_days
        self.z_win = z_win
        self.k = k
        self.hold_days = hold_days
        self.target_vol = target_vol
        self.size_cap = size_cap
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"AltOverreactionReversal({self.EXEC_MARKET},N{self.n_days}d,"
            f"z{self.z_win}d,k{self.k},H{self.hold_days}d)"
        )

    def reset(self) -> None:
        self._cur_day: Optional[int] = None
        self._day_close: float = 0.0
        self._daily_lr: deque = deque(maxlen=self.z_win + self.n_days + 5)
        self._prev_day_close: Optional[float] = None
        self._pos: int = 0            # 0 flat, +1 long, -1 short
        self._bars_held: int = 0      # hourly bars since entry
        self._hold_bars: int = self.hold_days * 24

    def _cum_z(self):
        lr = list(self._daily_lr)
        if len(lr) < self.z_win + self.n_days:
            return None
        cum = [sum(lr[i - self.n_days + 1:i + 1]) for i in range(len(lr))]
        recent = cum[-self.z_win:]
        mu = sum(recent) / len(recent)
        var = sum((x - mu) ** 2 for x in recent) / len(recent)
        sd = math.sqrt(var)
        if sd <= 0:
            return None
        return (cum[-1] - mu) / sd

    def _ann_vol(self):
        lr = list(self._daily_lr)[-self.z_win:]
        if len(lr) < self.z_win:
            return None
        mu = sum(lr) / len(lr)
        var = sum((r - mu) ** 2 for r in lr) / len(lr)
        if var <= 0:
            return None
        return math.sqrt(var) * math.sqrt(365.0)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        day = int(candle.ts // _DAY_S)

        # advance the holding clock on every bar we hold a position
        if self._pos != 0:
            self._bars_held += 1
            if self._bars_held >= self._hold_bars:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._bars_held = 0

        # accumulate into the current UTC day
        if self._cur_day is None:
            self._cur_day = day
            self._day_close = candle.close
            return Signal.HOLD
        if day == self._cur_day:
            self._day_close = candle.close
            return Signal.HOLD

        # new UTC day: finalize prior day's close -> daily log return
        if self._prev_day_close is not None and self._prev_day_close > 0 and self._day_close > 0:
            self._daily_lr.append(math.log(self._day_close / self._prev_day_close))
        self._prev_day_close = self._day_close
        self._cur_day = day
        self._day_close = candle.close

        # only consider a new entry when flat
        if self._pos != 0:
            return Signal.HOLD

        z = self._cum_z()
        av = self._ann_vol()
        if z is None or av is None:
            return Signal.HOLD

        close = candle.close
        if abs(z) < self.k or close <= 0:
            return Signal.HOLD

        frac = min(self.target_vol / av, self.size_cap)
        size = frac * ctx.account.equity / close
        if size <= 0:
            return Signal.HOLD

        if z > self.k:      # over-extended UP -> fade short
            ctx.market_order(self.EXEC_MARKET, Side.SHORT, size)
            self._pos = -1
            self._bars_held = 0
        elif z < -self.k:   # over-extended DOWN -> fade long
            ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
            self._pos = 1
            self._bars_held = 0
        return Signal.HOLD
