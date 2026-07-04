"""BTC 24-hour overreaction fade.

Sharp 24h moves in BTC-PERP overshoot fair value and partially revert over the
following day. Liquidation cascades force taker flow (longs liquidated into a
down-move, shorts squeezed into an up-move); the inventory the forced takers
hand to HLP / basis market-makers is warehoused and unwound over ~1 day, which
pulls price back. The signal standardizes the trailing 24h log-return by its
own rolling vol and fades the extreme: short after a +z spike, long after a -z
washout, then exits on a fixed timed hold and re-decides. Hourly decisions,
single-name directional on BTC-PERP.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcOverreactionFade(Strategy):
    """Fade standardized 24h BTC overreactions, timed hold, both legs."""

    EXEC_MARKET = "BTC-PERP"

    def __init__(
        self,
        ret_window: int = 24,      # hours over which the move is measured
        z_window: int = 720,       # trailing hours to standardize the 24h return
        thr: float = 2.0,          # |z| entry threshold
        hold_hours: int = 24,      # fixed timed hold
        long_only: bool = False,
        gross_frac: float = 0.5,
    ):
        self.ret_window = ret_window
        self.z_window = z_window
        self.thr = thr
        self.hold_hours = hold_hours
        self.long_only = long_only
        self.gross_frac = gross_frac
        self._closes: deque = deque()         # last ret_window+1 closes
        self._r: deque = deque()              # trailing 24h overlapping returns
        self._r_sum = 0.0
        self._r_sumsq = 0.0
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return (
            f"BtcOverreactionFade(r{self.ret_window}h,z{self.z_window}h,"
            f"t{self.thr:g},H{self.hold_hours}h,{leg},g{self.gross_frac:.1f})"
        )

    def reset(self) -> None:
        self._closes = deque()
        self._r = deque()
        self._r_sum = 0.0
        self._r_sumsq = 0.0
        self._pos = 0
        self._entry_ts = None

    def _push(self, close: float) -> Optional[float]:
        """Push one bar; return the standardized 24h return z or None in warmup."""
        if close <= 0:
            return None
        self._closes.append(close)
        if len(self._closes) > self.ret_window + 1:
            self._closes.popleft()
        if len(self._closes) <= self.ret_window:
            return None
        ref = self._closes[0]
        if ref <= 0:
            return None
        r = math.log(close / ref)
        self._r.append(r)
        self._r_sum += r
        self._r_sumsq += r * r
        if len(self._r) > self.z_window:
            old = self._r.popleft()
            self._r_sum -= old
            self._r_sumsq -= old * old
        n = len(self._r)
        if n < self.z_window // 2:
            return None
        mean = self._r_sum / n
        var = max(self._r_sumsq / n - mean * mean, 0.0)
        sd = var ** 0.5
        if sd <= 0:
            return None
        return (r - mean) / sd

    def _target(self, z: float) -> int:
        # Fade: extreme up -> short, extreme down -> long.
        tgt = -1 if z > self.thr else (1 if z < -self.thr else 0)
        if self.long_only and tgt < 0:
            tgt = 0
        return tgt

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        z = self._push(candle.close)
        ts = candle.ts

        # Exit on timed hold first.
        if self._pos != 0 and self._entry_ts is not None:
            if ts - self._entry_ts >= self.hold_hours * 3600:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._entry_ts = None
            else:
                return Signal.HOLD

        if z is None or self._pos != 0:
            return Signal.HOLD

        tgt = self._target(z)
        if tgt == 0:
            return Signal.HOLD

        price = candle.close
        if price <= 0:
            return Signal.HOLD
        size = self.gross_frac * ctx.account.equity / price
        if size <= 0:
            return Signal.HOLD
        side = Side.LONG if tgt > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._pos = tgt
        self._entry_ts = ts
        return Signal.HOLD
