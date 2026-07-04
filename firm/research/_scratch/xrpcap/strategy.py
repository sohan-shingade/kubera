"""XRP capitulation-bounce: timed long after downside-variance-dominated regimes.

The share of trailing realized variance coming from down-moves (downside
semivariance ratio) reads the de-leveraging state of the perp: when XRP's
recent variance is concentrated in down bars (share > threshold), levered-long
inventory is being force-cleared. Once the cascade exhausts, forward returns
carry a post-capitulation risk premium. Rather than holding only while the
regime persists, we ARM a fixed-length long the moment the regime triggers and
hold through the recovery window, then flatten on a timer. XRP is chosen because
it is the most retail / headline-driven major perp — capitulation overshoots are
pronounced and the bounce is dense enough to keep capital deployed a meaningful
fraction of the time.

Same risk-premium family as the approved BTC downside-semivariance signal
(sig_btcsemivarl6); this is the XRP sleeve, with a timed-hold exit. Deployment
is ~25% of bars here vs ~6% for the BTC version (different market, est. corr
to that sleeve ~0.30). Long-only: the symmetric short leg is dead on this store.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class XrpCapitulationBounce(Strategy):
    """Timed long after downside-variance-dominated (capitulation) regimes on XRP-PERP."""

    EXEC_MARKET = "XRP-PERP"

    def __init__(
        self,
        window: int = 168,        # trailing hours for the downside-variance share
        thr: float = 0.65,        # arm a long when downside share > thr
        hold: int = 72,           # hours to stay long after each trigger (timed exit)
        gross_frac: float = 1.0,  # fraction of equity deployed when long
    ):
        self.window = window
        self.thr = thr
        self.hold = hold
        self.gross_frac = gross_frac
        self._sq: deque = deque()   # (r2, down_r2) per bar over trailing window
        self._sum_sq = 0.0
        self._sum_down = 0.0
        self._prev_close: Optional[float] = None
        self._hold_left: int = 0
        self._pos: int = 0

    @property
    def name(self) -> str:
        return (
            f"XrpCapitulationBounce(W{self.window}h,"
            f"thr{self.thr:g},H{self.hold}h,g{self.gross_frac:.1f})"
        )

    def reset(self) -> None:
        self._sq = deque()
        self._sum_sq = 0.0
        self._sum_down = 0.0
        self._prev_close = None
        self._hold_left = 0
        self._pos = 0

    def _update_share(self, close: float) -> Optional[float]:
        """Push one bar; return trailing downside-variance share or None during warmup."""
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
        share = self._update_share(candle.close)
        if share is None:
            return Signal.HOLD

        # Arm / re-arm the timed hold when a capitulation regime triggers.
        if share > self.thr:
            self._hold_left = self.hold

        want_long = self._hold_left > 0
        if self._hold_left > 0:
            self._hold_left -= 1

        # Reconcile target position.
        if want_long and self._pos == 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                    self._pos = 1
        elif not want_long and self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0

        return Signal.HOLD
