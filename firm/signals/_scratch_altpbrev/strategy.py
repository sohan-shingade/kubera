"""Trend-gated pullback reversion (single alt perp, ARB on Hyperliquid).

Naive single-name alt reversion tests dead net-of-fees because it fades every
short-horizon move symmetrically -- so in a downtrend it repeatedly "buys the
dip" into a falling knife and in an uptrend it shorts every rip. That is the
IS-bull / OOS-bear sign-flip that kills undirected alt reversion.

Mechanism / friction: inside an established trend, the marginal short-horizon
counter-trend move is a LIQUIDITY event -- momentum-chasers and stop/liquidation
flow overshoot fair value against the prevailing direction, and the trend-
following cohort (CTAs, perp momentum desks) re-enters over the next ~day,
snapping price back toward the trend. The desk that fronts that snap-back must
warehouse perp inventory and its balance-sheet capacity is lumpy, so the
overshoot reverts slowly rather than instantly. We therefore fade a short-
horizon (24h) move ONLY when it is a *counter-trend pullback*: long a down-move
inside a 2-week (336h) uptrend, short an up-move inside a 2-week downtrend. The
trend-alignment gate deletes exactly the falling-knife / short-the-rocket legs
that make ungated reversion lose money.

The gate is load-bearing: on ARB, ungated (fade both directions regardless of
trend) is full-window negative; the trend-aligned version is positive. All
statistics are TRAILING ONLY -- trend measured from close[-1] vs close[-1-336],
z normalized by trailing 168h realized vol, current bar's own trailing history.
Deterministic entries (trend sign + trailing z + fixed hold) reproduce on the
bridge bit-for-bit.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class TrendGatedPullbackReversion(Strategy):
    """Fade a short-horizon move only when it is a counter-trend pullback; hold then flatten."""

    def __init__(
        self,
        trend_lb: int = 336,    # trend window (h) -- 2 weeks
        z_lb: int = 24,         # short-horizon move (h) we fade -- 1 day
        vol_lb: int = 168,      # realized-vol normalizer window (h)
        z_entry: float = 1.0,   # |z| of the move required to fade
        hold: int = 24,         # bars to hold before flattening
        capital_frac: float = 0.30,
    ):
        self.trend_lb = trend_lb
        self.z_lb = z_lb
        self.vol_lb = vol_lb
        self.z_entry = z_entry
        self.hold = hold
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"TrendGatedPullbackReversion(tw{self.trend_lb}h,zlb{self.z_lb}h,"
            f"z{self.z_entry:.1f},H{self.hold}h)"
        )

    def reset(self) -> None:
        self._side = 0          # -1 short, 0 flat, +1 long
        self._hold_left = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = self.trend_lb + self.vol_lb + self.z_lb + 2
        if len(history) < need:
            return Signal.HOLD

        # history INCLUDES the current candle at [-1] (bridge convention).
        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))

        # If holding, count down and flatten at expiry.
        if self._hold_left > 0:
            self._hold_left -= 1
            if self._hold_left == 0:
                ctx.close_position(candle.market)
                self._side = 0
            return Signal.HOLD

        # --- trailing realized vol (normalizer) ---
        vol = rets[-self.vol_lb:].std()
        if vol <= 0:
            return Signal.HOLD

        # --- 2-week trend direction (trailing) ---
        trend = np.sign(closes[-1] - closes[-1 - self.trend_lb])
        if trend == 0:
            return Signal.HOLD

        # --- short-horizon move to (maybe) fade, vol-normalized ---
        move = rets[-self.z_lb:].sum()
        z = move / (vol * np.sqrt(self.z_lb))

        # Trade ONLY counter-trend pullbacks aligned with the trend:
        #   uptrend  + down-move  -> LONG  (buy the dip)
        #   downtrend + up-move   -> SHORT (sell the rip)
        target = 0
        if trend > 0 and z < -self.z_entry:
            target = 1
        elif trend < 0 and z > self.z_entry:
            target = -1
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
