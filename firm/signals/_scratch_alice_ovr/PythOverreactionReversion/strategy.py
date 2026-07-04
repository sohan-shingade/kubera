"""Short-horizon overreaction reversion on INJ-PERP.

Hypothesis: INJ (a thin, retail-driven L1 perp) prints sharp 1-3h directional
thrusts on liquidation/forced-flow that overshoot fair value, then mean-revert
over the following day as the forced-flow cohort completes and passive liquidity
refills. We fade the thrust: when the trailing 3h cumulative return is large
relative to recent realized vol, take the opposite side and hold for a fixed
24h window, then flatten.

Single-market, symmetric long/short, executed via ctx.market_order so we capture
BOTH legs (the funding-paying long-the-dip leg AND the short-the-pump leg).
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class PythOverreactionReversion(Strategy):
    """Fade 3h INJ thrusts, hold 24h. z = ret_3h / (vol_168h * sqrt(3))."""

    def __init__(
        self,
        thrust_lb: int = 3,
        vol_lb: int = 168,
        z_thresh: float = 1.5,
        hold: int = 24,
        capital_frac: float = 0.28,
    ):
        self.thrust_lb = thrust_lb
        self.vol_lb = vol_lb
        self.z_thresh = z_thresh
        self.hold = hold
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return f"PythOverreactionReversion(lb{self.thrust_lb}h,z{self.z_thresh},H{self.hold}h)"

    def reset(self) -> None:
        self._side = 0          # -1 short, 0 flat, +1 long
        self._hold_left = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = self.vol_lb + self.thrust_lb + 2
        if len(history) < need:
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))
        vol = rets[-self.vol_lb:].std()
        if vol <= 0:
            return Signal.HOLD
        thrust = rets[-self.thrust_lb:].sum()
        z = thrust / (vol * np.sqrt(self.thrust_lb))

        # If currently in a held position, count it down.
        if self._hold_left > 0:
            self._hold_left -= 1
            if self._hold_left == 0:
                # window expired -> flatten
                ctx.close_position(candle.market)
                self._side = 0
            return Signal.HOLD

        # Flat: look for a fresh thrust to fade.
        target = 0
        if z > self.z_thresh:
            target = -1            # up-thrust -> short
        elif z < -self.z_thresh:
            target = 1             # down-thrust -> long

        if target == 0:
            return Signal.HOLD

        size = (ctx.account.cash * self.capital_frac) / candle.close
        if size <= 0:
            return Signal.HOLD
        side = Side.LONG if target == 1 else Side.SHORT
        ctx.market_order(candle.market, side, size)
        self._side = target
        self._hold_left = self.hold
        return Signal.HOLD
