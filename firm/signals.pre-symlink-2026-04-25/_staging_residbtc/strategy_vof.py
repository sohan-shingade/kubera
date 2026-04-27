"""SolFundingVolMomentum - SOL momentum gated by HIGH vol-of-funding regime.

Hypothesis: when the trailing 168h standard deviation of HL SOL-PERP
hourly funding rate is in the upper quartile of its 30-day distribution
(z > 0.5), positioning is volatile - retail churns long/short repeatedly.
The HL MM cohort absorbs that two-sided flow and ends with directional
inventory bias matching the SIGN of the most recent funding observation.
The MM unwind of that inventory over the next 24h pushes price in the
SAME direction as the funding sign: shorts being unwound = buying (price
up), longs being unwound = selling (price down).

Mechanism (named participants and frictions):
- Participants: HL SOL-PERP inventory MMs (Wintermute, GSR, Auros, B2C2,
  perp prop cohort, ~5 desks) on the absorbing side; high-frequency retail
  directional traders churning positions on the funding-volatile side.
- Friction: MM inventory cost. When funding vol-of-funding is high,
  retail has been wrong AND right within the same 168h window; the MM
  cohort has been on both sides but lands net biased in the direction of
  the LATEST extreme (because the latest extreme produced the most recent
  one-sided flow). MMs unwind by quoting tighter on one side over a 24h
  cycle.
- Why persists: requires real-time vol-of-funding computation alongside
  funding sign tracking; most SOL-PERP traders use only funding LEVEL,
  not its trailing volatility. The cohort that runs vol-aware quoting is
  small (~3-5 desks). Capacity is bounded by the inventory absorption
  bandwidth of those desks - on the order of $20M.

Pre-registered variants (6 total, this file ships v1 DEFAULT):
  v1 (DEFAULT): vof_lb=168, vof_z_lb=720, vof_z_thr=0.5, hold=24
  v2:           vof_lb=168, vof_z_lb=720, vof_z_thr=1.0, hold=24
  v3:           vof_lb=168, vof_z_lb=720, vof_z_thr=0.5, hold=12
  v4:           vof_lb=168, vof_z_lb=720, vof_z_thr=0.5, hold=48
  v5:           vof_lb=336, vof_z_lb=720, vof_z_thr=0.5, hold=24
  v6:           vof_lb=168, vof_z_lb=336, vof_z_thr=0.5, hold=24
related_signals_tried = 6.

Single-leg execution on Hyperliquid SOL-PERP. Hourly bars.
"""
from __future__ import annotations
import math
from typing import List, Optional
import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolFundingVolMomentum(Strategy):
    def __init__(
        self,
        vof_lookback: int = 168,
        vof_z_lookback: int = 720,
        vof_z_threshold: float = 0.5,
        hold_hours: int = 24,
        position_frac: float = 0.5,
    ) -> None:
        self.vof_lookback = int(vof_lookback)
        self.vof_z_lookback = int(vof_z_lookback)
        self.vof_z_threshold = float(vof_z_threshold)
        self.hold_hours = int(hold_hours)
        self.position_frac = float(position_frac)
        self.vof_history: List[float] = []
        self.entry_side: Optional[Side] = None
        self.entry_bar: int = -1
        self.bar_count: int = 0

    @property
    def name(self) -> str:
        return (
            f"SolFundingVolMomentum(vlb={self.vof_lookback},"
            f"zlb={self.vof_z_lookback},zt={self.vof_z_threshold},"
            f"h={self.hold_hours})"
        )

    def reset(self) -> None:
        self.vof_history = []
        self.entry_side = None
        self.entry_bar = -1
        self.bar_count = 0

    def on_candle(self, candle, history, ctx=None):
        self.bar_count += 1
        if ctx is None:
            return Signal.HOLD

        # Manage open position: timed exit
        if self.entry_side is not None:
            if self.bar_count - self.entry_bar >= self.hold_hours:
                try:
                    ctx.close_position("SOL-PERP")
                except Exception:
                    pass
                self.entry_side = None
                self.entry_bar = -1
            return Signal.HOLD

        try:
            fr_hist = ctx.get_funding_rates("SOL-PERP", lookback=self.vof_lookback)
        except Exception:
            return Signal.HOLD
        if not fr_hist or len(fr_hist) < self.vof_lookback:
            return Signal.HOLD
        rates = np.asarray([float(r[1]) for r in fr_hist], dtype=float)
        if not np.isfinite(rates).all():
            return Signal.HOLD

        vof = float(np.std(rates, ddof=0))
        if not math.isfinite(vof):
            return Signal.HOLD
        self.vof_history.append(vof)
        if len(self.vof_history) > self.vof_z_lookback + 8:
            self.vof_history = self.vof_history[-(self.vof_z_lookback + 8):]
        if len(self.vof_history) < self.vof_z_lookback:
            return Signal.HOLD

        win = np.asarray(self.vof_history[-self.vof_z_lookback:], dtype=float)
        mu = float(np.mean(win))
        sd = float(np.std(win, ddof=0))
        if sd <= 0.0:
            return Signal.HOLD
        z = (vof - mu) / sd
        if not math.isfinite(z) or z < self.vof_z_threshold:
            return Signal.HOLD

        latest_funding = float(rates[-1])
        if latest_funding > 0.0:
            target = Side.LONG
        elif latest_funding < 0.0:
            target = Side.SHORT
        else:
            return Signal.HOLD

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
            ctx.market_order("SOL-PERP", target, size, tag="vof_mom")
        except Exception:
            return Signal.HOLD
        self.entry_side = target
        self.entry_bar = self.bar_count
        return Signal.HOLD
