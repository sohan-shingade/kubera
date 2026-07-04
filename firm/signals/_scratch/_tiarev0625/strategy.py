"""TIA short-horizon symmetric reversion.

Hypothesis: TIA-PERP (Celestia) is a thin, narrative-driven L1 token whose
hourly tape is dominated by levered retail and a small set of momentum bots.
Sharp ~1-day moves (>=5%) systematically overshoot fair value because the
marginal participant is a price-chasing taker, not an inventory-managing
maker. Liquidity providers and basis desks fade the dislocation over the next
~2 days, so a move of either sign mean-reverts. We fade both directions
(long after a >=5% 24h drop, short after a >=5% 24h rip) and exit on a 48h
timer. Symmetric, so it is not a disguised net-long beta bet — that matters
because every directional TIA edge has flipped across the 2024-bull /
2025-bear regime boundary.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class TiaShortHorizonReversion(Strategy):
    """Fade >=thr 24h moves on TIA-PERP, exit on a fixed 48h timer."""

    def __init__(self, lookback: int = 24, threshold: float = 0.05,
                 hold: int = 48, notional: float = 9500.0):
        self.lookback = lookback
        self.threshold = threshold
        self.hold = hold
        self.notional = notional
        self._bars_held = 0

    @property
    def name(self) -> str:
        return (f"TiaShortHorizonReversion(L{self.lookback}h,"
                f"thr{self.threshold},H{self.hold}h)")

    def reset(self) -> None:
        self._bars_held = 0

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None or len(history) < self.lookback + 1:
            return Signal.HOLD

        positions = ctx.positions
        have_pos = bool(positions)

        if have_pos:
            # Timed exit.
            self._bars_held += 1
            if self._bars_held >= self.hold:
                ctx.close_position(candle.market)
                self._bars_held = 0
            return Signal.HOLD

        # Flat: look for an overshoot to fade.
        past = history[-1 - self.lookback].close
        if past <= 0:
            return Signal.HOLD
        r = candle.close / past - 1.0
        size = self.notional / candle.close
        if size <= 0:
            return Signal.HOLD

        if r >= self.threshold:
            ctx.market_order(candle.market, Side.SHORT, size)
            self._bars_held = 0
        elif r <= -self.threshold:
            ctx.market_order(candle.market, Side.LONG, size)
            self._bars_held = 0
        return Signal.HOLD
