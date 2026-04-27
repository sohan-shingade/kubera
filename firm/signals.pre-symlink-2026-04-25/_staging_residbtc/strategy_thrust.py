"""SolThrustFundingFade — fade large-bar thrusts that align with funding-overcrowdedness.

Hypothesis: on Hyperliquid SOL-PERP hourly bars, when (a) the bar's
absolute log-return exceeds its trailing 168h volatility scale by more than
z_thr_thrust standard deviations AND (b) the bar's direction aligns with
the sign of the current hourly funding rate (i.e. the move is into the
already-paying side), the next ~6 hours mean-revert against the bar's
direction.

Mechanism (named participants and frictions):
- Participants: HL SOL-PERP inventory-aware market makers (Wintermute,
  Amber, GSR, perp MM cohort) on the absorbing side; late-arriving retail
  directional traders piling in on the funding-paying side.
- Friction: MM inventory cost. When funding is positive AND a thrust-up
  bar prints, longs are paying funding AND piling into the offer near the
  high. The MM cohort absorbs that flow into short inventory; their
  fair-value model then recycles via tightening the bid / widening the
  offer over the next 2-8 hours, which is exactly the price reversal we
  trade.
- Why persists: capacity-limited. Inventory-aware quoting requires
  per-name VaR, real-time funding receivables tracking, and HL-specific
  risk infra; only a handful of desks run this well on SOL. Their unwind
  speed is bounded by their book turnover. The reversion is therefore not
  arbed away on the multi-hour horizon, only at minute scales.

Pre-registered variants (6 total, this file ships v1 DEFAULT):
  v1 (DEFAULT): vol_lb=168, z_thr=2.0, hold=6,  fund_sign_strict=True
  v2:           vol_lb=168, z_thr=2.5, hold=6,  fund_sign_strict=True
  v3:           vol_lb=168, z_thr=2.0, hold=4,  fund_sign_strict=True
  v4:           vol_lb=168, z_thr=2.0, hold=8,  fund_sign_strict=True
  v5:           vol_lb=336, z_thr=2.0, hold=6,  fund_sign_strict=True
  v6:           vol_lb=168, z_thr=2.0, hold=6,  fund_sign_strict=False  (no gate)
related_signals_tried = 6.

Single-leg execution on Hyperliquid SOL-PERP. Hourly bars. No pyramiding
(cooldown enforced via entry_side guard).
"""
from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolThrustFundingFade(Strategy):
    def __init__(
        self,
        vol_lookback: int = 168,
        z_thrust: float = 2.0,
        hold_hours: int = 6,
        funding_sign_strict: bool = True,
        position_frac: float = 0.5,
    ) -> None:
        self.vol_lookback = int(vol_lookback)
        self.z_thrust = float(z_thrust)
        self.hold_hours = int(hold_hours)
        self.funding_sign_strict = bool(funding_sign_strict)
        self.position_frac = float(position_frac)
        self.entry_bar: int = -1
        self.entry_side: Optional[Side] = None
        self.bar_count: int = 0

    @property
    def name(self) -> str:
        return (
            f"SolThrustFundingFade(vlb={self.vol_lookback},"
            f"z={self.z_thrust},h={self.hold_hours},"
            f"fs={int(self.funding_sign_strict)})"
        )

    def reset(self) -> None:
        self.entry_bar = -1
        self.entry_side = None
        self.bar_count = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        self.bar_count += 1
        need = self.vol_lookback + 2
        if len(history) < need or ctx is None:
            return Signal.HOLD

        # Manage open position first: timed exit.
        if self.entry_side is not None:
            held = self.bar_count - self.entry_bar
            if held >= self.hold_hours:
                try:
                    ctx.close_position("SOL-PERP")
                except Exception:
                    pass
                self.entry_side = None
                self.entry_bar = -1
            return Signal.HOLD

        closes = np.asarray([c.close for c in history[-need:]], dtype=float)
        if (closes <= 0).any():
            return Signal.HOLD
        rets = np.diff(np.log(closes))
        if len(rets) < self.vol_lookback:
            return Signal.HOLD
        win = rets[-self.vol_lookback:]
        sd = float(np.std(win, ddof=0))
        if sd <= 0.0 or not math.isfinite(sd):
            return Signal.HOLD

        last_ret = float(rets[-1])
        z = last_ret / sd
        if not math.isfinite(z) or abs(z) < self.z_thrust:
            return Signal.HOLD

        # Funding-sign gate. Use most recent HL funding rate for SOL-PERP.
        if self.funding_sign_strict:
            try:
                fr = ctx.get_funding_rate("SOL-PERP")
            except Exception:
                fr = None
            if fr is None or not math.isfinite(float(fr)):
                return Signal.HOLD
            fr_v = float(fr)
            # "Aligns with funding-paying side":
            #   funding > 0 (longs paying) AND up-thrust  → fade by going SHORT
            #   funding < 0 (shorts paying) AND down-thrust → fade by going LONG
            if fr_v > 0.0 and z >= self.z_thrust:
                target_side = Side.SHORT
            elif fr_v < 0.0 and z <= -self.z_thrust:
                target_side = Side.LONG
            else:
                return Signal.HOLD
        else:
            # Pure thrust-reversion (no gate).
            target_side = Side.SHORT if z >= self.z_thrust else Side.LONG

        try:
            equity = float(ctx.account.equity)
        except Exception:
            return Signal.HOLD
        price = float(candle.close)
        if price <= 0 or equity <= 0 or not math.isfinite(equity):
            return Signal.HOLD
        size = (equity * self.position_frac) / price
        if size <= 0 or not math.isfinite(size):
            return Signal.HOLD

        try:
            ctx.market_order("SOL-PERP", target_side, size, tag="thrust_fade")
        except Exception:
            return Signal.HOLD
        self.entry_side = target_side
        self.entry_bar = self.bar_count
        return Signal.HOLD
