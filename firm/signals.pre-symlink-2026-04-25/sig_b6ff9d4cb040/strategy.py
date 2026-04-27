"""FundingSlopeReversion: fade the slope of EMA-smoothed funding.

Hypothesis: when EMA(funding, short_h) - EMA(funding, long_h) deviates
significantly from its trailing distribution (a z-score on the slope),
the funding curve has reached an *acceleration extreme* in positioning.
The price drift over the next funding cycle is back toward the long-window
mean — i.e., AGAINST the recent slope direction.

Mechanism (named friction):
- Participants: Hyperliquid SOL-PERP market makers (Wintermute, GSR, Amber,
  professional perp MMs) and the cohort of late retail directional traders
  who chase a trend until funding extremes form.
- Friction: MM inventory cost. When funding accelerates positively, longs
  are piling in; the MM cohort absorbs that flow at the offer and accumulates
  short inventory. Funding receipts compensate them for carry, but the
  inventory itself is a separate, growing cost they must recycle. The recycle
  walks the price back: tightening their offer / widening their bid generates
  passive sell pressure that reverses the recent slope-up. The mirror holds
  for negative slope.
- Why persists: capacity. Inventory-aware quoting requires real-time
  position limits AND venue-specific risk infra; only a few desks run it on
  HL SOL.

Single-market, single-leg execution on Hyperliquid SOL-PERP. Hourly bars,
24-hour timed exit, no pyramiding (cooldown == hold_hours).

Pre-registered variant set (5 total):
  v1 (DEFAULT): sh=24, lh=168, zlb=168, z=1.5, hold=24h
  v2:           sh=24, lh=168, zlb=168, z=2.0, hold=24h
  v3:           sh=12, lh=168, zlb=168, z=1.5, hold=24h
  v4:           sh=24, lh=336, zlb=168, z=1.5, hold=24h
  v5:           sh=24, lh=168, zlb=336, z=1.5, hold=24h
This file ships v1 only. related_signals_tried = 5.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np

from flint.models import Candle, Side, Signal
from flint.strategy.base import Strategy


class FundingSlopeReversion(Strategy):
    """Funding-slope reversion on Hyperliquid SOL-PERP.

    Signal: z-score of (EMA_short - EMA_long) of the venue funding rate.
    Action: when |z| >= entry_z and flat, take a position OPPOSITE to the
            slope sign (positive slope -> short, negative slope -> long),
            hold for `hold_hours` bars, then exit. Cooldown = hold_hours.
    """

    def __init__(
        self,
        short_halflife_h: int = 24,
        long_halflife_h: int = 168,
        z_lookback_h: int = 168,
        entry_z: float = 1.5,
        hold_hours: int = 24,
        position_fraction: float = 0.5,
    ) -> None:
        self.short_halflife_h = int(short_halflife_h)
        self.long_halflife_h = int(long_halflife_h)
        self.z_lookback_h = int(z_lookback_h)
        self.entry_z = float(entry_z)
        self.hold_hours = int(hold_hours)
        self.position_fraction = float(position_fraction)
        # State
        self._ema_short: Optional[float] = None
        self._ema_long: Optional[float] = None
        self._slope_history: List[float] = []
        self._bars_in_position: int = 0

    @property
    def name(self) -> str:
        return (
            f"FundingSlopeRev(sh={self.short_halflife_h},lh={self.long_halflife_h},"
            f"zlb={self.z_lookback_h},z={self.entry_z},hold={self.hold_hours}h)"
        )

    def reset(self) -> None:
        self._ema_short = None
        self._ema_long = None
        self._slope_history = []
        self._bars_in_position = 0

    @classmethod
    def parameters(cls) -> Dict[str, dict]:
        return {
            "short_halflife_h": {"type": "int", "low": 6, "high": 72, "default": 24},
            "long_halflife_h":  {"type": "int", "low": 72, "high": 504, "default": 168},
            "z_lookback_h":     {"type": "int", "low": 72, "high": 504, "default": 168},
            "entry_z":          {"type": "float", "low": 1.0, "high": 3.0, "default": 1.5},
            "hold_hours":       {"type": "int", "low": 6, "high": 72, "default": 24},
            "position_fraction": {"type": "float", "low": 0.1, "high": 0.95, "default": 0.5},
        }

    @staticmethod
    def _alpha_for_halflife(h: int) -> float:
        # alpha s.t. EMA weight halves after h bars
        return 1.0 - 2.0 ** (-1.0 / float(h))

    def _update_emas(self, x: float) -> None:
        a_s = self._alpha_for_halflife(self.short_halflife_h)
        a_l = self._alpha_for_halflife(self.long_halflife_h)
        if self._ema_short is None:
            self._ema_short = x
            self._ema_long = x
        else:
            self._ema_short = a_s * x + (1.0 - a_s) * self._ema_short
            self._ema_long = a_l * x + (1.0 - a_l) * self._ema_long

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        # Need ctx (must read funding rates).
        if ctx is None:
            return Signal.HOLD

        latest_rate = ctx.get_funding_rate(candle.market)
        if latest_rate is None:
            # Without funding data this strategy cannot signal. Sit out cleanly.
            return Signal.HOLD

        self._update_emas(float(latest_rate))
        slope = float(self._ema_short - self._ema_long)
        self._slope_history.append(slope)
        if len(self._slope_history) > self.z_lookback_h + 8:
            self._slope_history = self._slope_history[-(self.z_lookback_h + 8):]

        # Manage existing position: timed exit after hold_hours bars.
        pos = ctx.position(candle.market) if hasattr(ctx, "position") else None
        if pos is not None:
            self._bars_in_position += 1
            if self._bars_in_position >= self.hold_hours:
                ctx.close_position(candle.market)
                self._bars_in_position = 0
            return Signal.HOLD

        # Not in position - evaluate entry.
        if len(self._slope_history) < self.z_lookback_h + 1:
            return Signal.HOLD

        window = np.asarray(self._slope_history[-(self.z_lookback_h + 1):-1], dtype=float)
        mu = float(window.mean())
        sd = float(window.std())
        if sd < 1e-12:
            return Signal.HOLD
        z = (slope - mu) / sd
        if abs(z) < self.entry_z:
            return Signal.HOLD

        # Reversion: fade the slope. Positive slope -> short, negative -> long.
        side = Side.SHORT if slope > 0 else Side.LONG
        cash = float(ctx.account.cash)
        notional = cash * self.position_fraction
        size = notional / float(candle.close) if candle.close > 0 else 0.0
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(candle.market, side, size, tag="slope_fade_entry")
        self._bars_in_position = 1
        return Signal.HOLD
