"""Daily price z-score mean reversion on a single alt perp.

Classic short-horizon reversion: once per day at 00:00 UTC, standardize the last
close against the trailing LOOKBACK-hour mean/std and take a fixed-fraction
position AGAINST the deviation (long when the price is z<0 below its mean, short
when z>0 above). Single market, single venue -> clean aligned data; we read the
trailing window from the `history` argument so the strategy runs on the fast
deterministic path. Flatten-and-reopen-to-fixed-fraction sizing caps exposure to
GROSS*equity, resets daily, keeps capital continuously deployed.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltZReversion(Strategy):
    """Daily fixed-fraction fade of a single alt's trailing price z-score."""

    def __init__(
        self,
        lookback: int = 168,
        z_scale: float = 1.5,
        gross: float = 0.50,
        entry_hour: int = 0,
    ):
        self.lookback = lookback
        self.z_scale = z_scale
        self.gross = gross
        self.entry_hour = entry_hour
        self._pos = 0

    @property
    def name(self) -> str:
        return f"AltZReversion(lb{self.lookback},zs{self.z_scale:.1f},g{self.gross:.2f})"

    def reset(self) -> None:
        self._pos = 0

    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if self._hour(candle.ts) != self.entry_hour:
            return Signal.HOLD
        if len(history) < self.lookback + 1:
            return Signal.HOLD

        closes = [c.close for c in history[-(self.lookback + 1):]]
        window = closes[:-1]
        px = closes[-1]
        m = sum(window) / len(window)
        sd = math.sqrt(sum((x - m) ** 2 for x in window) / len(window))
        if sd <= 1e-12 or px <= 0:
            return Signal.HOLD
        z = (px - m) / sd

        frac = max(-1.0, min(1.0, -z / self.z_scale))  # fade
        desired = 1 if frac > 1e-6 else (-1 if frac < -1e-6 else 0)

        if ctx is None:
            # signal-only fallback path
            if desired > 0:
                return Signal.BUY
            if desired < 0:
                return Signal.SELL
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(candle.market)
            self._pos = 0
        if desired == 0:
            return Signal.HOLD
        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD
        size = abs(frac) * self.gross * eq / px
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(candle.market, Side.LONG if desired > 0 else Side.SHORT, size)
        self._pos = desired
        return Signal.HOLD
