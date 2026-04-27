"""SolThrustFundingRide — ride large-bar thrusts that align with funding-overcrowdedness.

Inverse-direction test of SolThrustFundingFade. Staging-only — not for submission.
Mechanism rationale would be: institutional momentum continuation on
funding-overpriced thrusts as crowd-piling-in pushes price further.
"""
from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolThrustFundingRide(Strategy):
    def __init__(
        self,
        vol_lookback: int = 168,
        z_thrust: float = 2.0,
        hold_hours: int = 6,
        position_frac: float = 0.5,
    ) -> None:
        self.vol_lookback = int(vol_lookback)
        self.z_thrust = float(z_thrust)
        self.hold_hours = int(hold_hours)
        self.position_frac = float(position_frac)
        self.entry_bar = -1
        self.entry_side: Optional[Side] = None
        self.bar_count = 0

    @property
    def name(self) -> str:
        return f"SolThrustFundingRide(vlb={self.vol_lookback},z={self.z_thrust},h={self.hold_hours})"

    def reset(self) -> None:
        self.entry_bar = -1
        self.entry_side = None
        self.bar_count = 0

    def on_candle(self, candle, history, ctx=None):
        self.bar_count += 1
        need = self.vol_lookback + 2
        if len(history) < need or ctx is None:
            return Signal.HOLD

        if self.entry_side is not None:
            if self.bar_count - self.entry_bar >= self.hold_hours:
                try: ctx.close_position("SOL-PERP")
                except Exception: pass
                self.entry_side = None
                self.entry_bar = -1
            return Signal.HOLD

        closes = np.asarray([c.close for c in history[-need:]], dtype=float)
        if (closes <= 0).any(): return Signal.HOLD
        rets = np.diff(np.log(closes))
        if len(rets) < self.vol_lookback: return Signal.HOLD
        sd = float(np.std(rets[-self.vol_lookback:], ddof=0))
        if sd <= 0.0: return Signal.HOLD
        z = float(rets[-1]) / sd
        if not math.isfinite(z) or abs(z) < self.z_thrust:
            return Signal.HOLD

        try: fr = ctx.get_funding_rate("SOL-PERP")
        except Exception: fr = None
        if fr is None or not math.isfinite(float(fr)): return Signal.HOLD
        fr_v = float(fr)
        if fr_v > 0.0 and z >= self.z_thrust:
            target_side = Side.LONG  # ride the up-thrust
        elif fr_v < 0.0 and z <= -self.z_thrust:
            target_side = Side.SHORT  # ride the down-thrust
        else:
            return Signal.HOLD

        try: equity = float(ctx.account.equity)
        except Exception: return Signal.HOLD
        price = float(candle.close)
        if price <= 0 or equity <= 0: return Signal.HOLD
        size = (equity * self.position_frac) / price
        if size <= 0: return Signal.HOLD
        try: ctx.market_order("SOL-PERP", target_side, size, tag="thrust_ride")
        except Exception: return Signal.HOLD
        self.entry_side = target_side
        self.entry_bar = self.bar_count
        return Signal.HOLD
