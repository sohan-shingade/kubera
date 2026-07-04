"""Vol-regime-gated overreaction reversion on LINK-PERP.

Hypothesis: LINK is a liquid-but-retail-heavy alt whose price reverts after sharp
multi-hour thrusts ONLY when the market is in an elevated-volatility regime. In
high-vol regimes the thrusts are liquidation/forced-flow driven and overshoot
fair value, snapping back over the following day as the forced cohort completes
and passive liquidity refills. In calm regimes the same thrusts are
information-driven and CONTINUE (trend), so an ungated fade loses. The vol-regime
gate is therefore load-bearing: it separates the revert regime from the trend
regime.

Mechanism / friction: forced de-leveraging (liquidation engines + margin calls)
mechanically overshoots in thin order books, and the snap-back window (~1 day) is
too short and too capacity-limited for the large basis desks to fully arb. The
edge is a microstructure overshoot, not a macro view.

Single-market, symmetric long/short, executed via ctx.market_order so we capture
both the short-the-pump and long-the-dip legs. Hold a fixed 24h window then flat.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class LinkVolGatedReversion(Strategy):
    """Fade 6h LINK thrusts (z>1.5), but only in the top-30% trailing-vol regime.

    z = ret_6h / (vol_168h * sqrt(6)); gate = vol_168h >= 70th pctile of its own
    trailing-720h distribution; hold 24h.
    """

    def __init__(
        self,
        thrust_lb: int = 6,
        vol_lb: int = 168,
        z_thresh: float = 1.5,
        gate_pctile: float = 70.0,
        gate_lb: int = 720,
        hold: int = 24,
        capital_frac: float = 0.28,
    ):
        self.thrust_lb = thrust_lb
        self.vol_lb = vol_lb
        self.z_thresh = z_thresh
        self.gate_pctile = gate_pctile
        self.gate_lb = gate_lb
        self.hold = hold
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"LinkVolGatedReversion(lb{self.thrust_lb}h,z{self.z_thresh},"
            f"p{int(self.gate_pctile)},H{self.hold}h)"
        )

    def reset(self) -> None:
        self._side = 0          # -1 short, 0 flat, +1 long
        self._hold_left = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # Need enough history to compute a trailing-720h distribution of the
        # 168h-vol, which itself needs vol_lb returns at each point.
        need = self.gate_lb + self.vol_lb + self.thrust_lb + 2
        if len(history) < need:
            return Signal.HOLD

        # If currently holding, count down and flatten on expiry.
        if self._hold_left > 0:
            self._hold_left -= 1
            if self._hold_left == 0:
                ctx.close_position(candle.market)
                self._side = 0
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))

        # Current trailing realized vol (168h of hourly log returns).
        vol_now = rets[-self.vol_lb:].std()
        if vol_now <= 0:
            return Signal.HOLD

        # Trailing-720h distribution of the SAME 168h-vol statistic, sampled
        # hourly, to define the regime gate. Use a strided set of recent points
        # for the percentile (every 6h over the gate window keeps it cheap and
        # deterministic).
        vol_hist = []
        # index into rets: last usable is len(rets)-1 (==vol_now). Step back.
        end = len(rets)
        for j in range(end - self.gate_lb, end, 6):
            seg = rets[j - self.vol_lb:j]
            if len(seg) == self.vol_lb:
                vol_hist.append(seg.std())
        if len(vol_hist) < 20:
            return Signal.HOLD
        gate_level = np.percentile(np.array(vol_hist), self.gate_pctile)
        if vol_now < gate_level:
            return Signal.HOLD

        # Thrust z-score.
        thrust = rets[-self.thrust_lb:].sum()
        z = thrust / (vol_now * np.sqrt(self.thrust_lb))

        target = 0
        if z > self.z_thresh:
            target = -1            # up-thrust -> fade short
        elif z < -self.z_thresh:
            target = 1             # down-thrust -> fade long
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
