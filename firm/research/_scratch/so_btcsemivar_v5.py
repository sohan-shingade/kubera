"""BTC downside-semivariance regime timing.

The share of realized variance coming from down-moves (downside semivariance
ratio, RSV) reads the de-leveraging state of the market: liquidation cascades
concentrate variance in down bars while levered-long inventory is cleared —
once cleared, forward returns carry a post-capitulation risk premium (long).
Upside-dominated variance marks leveraged FOMO melt-ups that over-extend
positioning (short). Orthogonal to vol level and to recent return sign.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcSemivarRegime(Strategy):
    """Long downside-variance-dominated regimes, short upside-dominated, on BTC-PERP."""

    EXEC_MARKET = "BTC-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        window: int = 336,        # trailing hours for the RSV ratio
        hi: float = 0.6,         # long when RSV > hi
        lo: float = 0.4,         # short when RSV < lo
        mode: str = "alwaysin",      # 'level' | 'z' | 'alwaysin'
        smooth_hours: int = 24,    # EMA span on RSV; 0 = none
        z_window: int = 720,      # trailing window for mode='z'
        long_only: bool = False,
        gross_frac: float = 1.0,
    ):
        self.window = window
        self.hi = hi
        self.lo = lo
        self.mode = mode
        self.smooth_hours = smooth_hours
        self.z_window = z_window
        self.long_only = long_only
        self.gross_frac = gross_frac
        self._sq: deque = deque()      # (r2, is_down) per bar
        self._sum_sq = 0.0
        self._sum_down = 0.0
        self._rsv_hist: deque = deque()
        self._rsv_sum = 0.0
        self._rsv_sumsq = 0.0
        self._ema: Optional[float] = None
        self._prev_close: Optional[float] = None
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return (
            f"BtcSemivarRegime(W{self.window}h,{self.mode},"
            f"{self.lo:g}/{self.hi:g},S{self.smooth_hours}h,{leg},"
            f"g{self.gross_frac:.1f})"
        )

    def reset(self) -> None:
        self._sq = deque()
        self._sum_sq = 0.0
        self._sum_down = 0.0
        self._rsv_hist = deque()
        self._rsv_sum = 0.0
        self._rsv_sumsq = 0.0
        self._ema = None
        self._prev_close = None
        self._pos = 0
        self._entry_ts = None

    # --- signal ---

    def _update(self, close: float) -> Optional[float]:
        """Push one bar; return smoothed RSV (or z) or None during warmup."""
        if self._prev_close is None or self._prev_close <= 0 or close <= 0:
            self._prev_close = close
            return None
        r = math.log(close / self._prev_close)
        self._prev_close = close
        r2 = r * r
        down = r2 if r < 0 else 0.0
        self._sq.append((r2, down))
        self._sum_sq += r2
        self._sum_down += down
        if len(self._sq) > self.window:
            o_r2, o_down = self._sq.popleft()
            self._sum_sq -= o_r2
            self._sum_down -= o_down
        if len(self._sq) < self.window or self._sum_sq <= 0:
            return None
        rsv = self._sum_down / self._sum_sq

        if self.smooth_hours > 0:
            alpha = 2.0 / (self.smooth_hours + 1.0)
            self._ema = rsv if self._ema is None else alpha * rsv + (1 - alpha) * self._ema
            rsv = self._ema

        if self.mode != "z":
            return rsv

        self._rsv_hist.append(rsv)
        self._rsv_sum += rsv
        self._rsv_sumsq += rsv * rsv
        if len(self._rsv_hist) > self.z_window:
            old = self._rsv_hist.popleft()
            self._rsv_sum -= old
            self._rsv_sumsq -= old * old
        n = len(self._rsv_hist)
        if n < self.z_window // 2:
            return None
        mean = self._rsv_sum / n
        var = max(self._rsv_sumsq / n - mean * mean, 0.0)
        sd = var ** 0.5
        if sd <= 0:
            return None
        return (rsv - mean) / sd

    def _target_pos(self, stat: float) -> int:
        if self.mode == "alwaysin":
            tgt = 1 if stat > 0.5 else -1
        elif self.mode == "z":
            tgt = 1 if stat > 1.0 else (-1 if stat < -1.0 else 0)
        else:
            tgt = 1 if stat > self.hi else (-1 if stat < self.lo else 0)
        if self.long_only and tgt < 0:
            tgt = 0
        return tgt

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        stat = self._update(candle.close)
        if stat is None:
            return Signal.HOLD
        tgt = self._target_pos(stat)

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
