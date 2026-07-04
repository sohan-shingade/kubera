"""Alt downside-semivariance capitulation bounce (long-only).

The share of realized variance coming from down-moves (downside semivariance
ratio, RSV = sum(r^2 | r<0) / sum(r^2) over a trailing window) reads the
de-leveraging state of an alt perp. Liquidation cascades concentrate variance
in down bars while levered-long retail inventory is force-sold by the HL
liquidation engine into a thin book; once that inventory is cleared, the
marginal forced seller is gone and forward returns carry a post-capitulation
long premium. We hold long while RSV is high (down-variance-dominated regime),
flat otherwise. Long-only: the alt long-funding tax kills the symmetric short
leg. Same mechanism the firm booked on BTC (BtcSemivarRegime); tested here on a
single alt where leverage crowding is more extreme.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltSemivarBounce(Strategy):
    """Long an alt while its downside-semivariance ratio is regime-high."""

    EXEC_MARKET = "DOGE-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        window: int = 336,       # trailing hours for the RSV ratio
        hi: float = 0.55,        # long when RSV > hi
        gross_frac: float = 1.0,
    ):
        self.window = window
        self.hi = hi
        self.gross_frac = gross_frac
        self._sq: deque = deque()      # (r2, down_r2) per bar
        self._sum_sq = 0.0
        self._sum_down = 0.0
        self._prev_close: Optional[float] = None
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return f"AltSemivarBounce({self.EXEC_MARKET},W{self.window}h,hi{self.hi:g},L)"

    def reset(self) -> None:
        self._sq = deque()
        self._sum_sq = 0.0
        self._sum_down = 0.0
        self._prev_close = None
        self._pos = 0
        self._entry_ts = None

    def _update(self, close: float) -> Optional[float]:
        """Push one bar; return trailing RSV or None during warmup."""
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
        return self._sum_down / self._sum_sq

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        rsv = self._update(candle.close)
        if rsv is None:
            return Signal.HOLD
        tgt = 1 if rsv > self.hi else 0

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
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = tgt
                    self._entry_ts = ts
        return Signal.HOLD
