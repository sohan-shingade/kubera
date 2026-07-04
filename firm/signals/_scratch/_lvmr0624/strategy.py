"""Low-vol-gated mean reversion — fade deviations from the 48h mean ONLY in
compression regimes, flat during high-vol trends.

Mechanism: in a compression regime (48h realized vol below 336h realized vol),
inventory-averse Hyperliquid market makers (HLP + pro MMs) quote tight two-sided
and lean against transient order flow to hold flat inventory, so hourly close
deviations from the local 48h mean revert as MMs rebalance. When short-horizon
vol rises above the long-horizon level, directional flow (liquidations, momentum
chasers) overwhelms MM inventory limits and deviations EXTEND rather than revert,
so the gate turns the book OFF. We are therefore FLAT during exactly the high-vol
trends that flip directional alt strategies sign between IS and OOS.

Trade rule (symmetric, both sides):
  z = (close - SMA48) / std48
  gate ON  := realized_vol(48h) < realized_vol(336h)         (compression)
  enter SHORT when gate and z >= +z_entry ; LONG when gate and z <= -z_entry
  exit when |z| <= z_exit, OR gate turns OFF, OR max_hold hours elapsed.

Reproducibility notes (mirrors the booked LinkFlushReversion discipline):
- Hourly bars, ONE decision per UTC hour, gated by candle.ts (hour index) so a
  duplicated primary bar cannot corrupt the holding clock.
- Everything computed from the primary `history` stream + current candle (the
  single-market bridge path does NOT populate ctx.get_candles).
- Defensive venue=='pyth' filter so a future multi-venue backfill cannot poison
  the stream.
- Deterministic hourly state machine -> bit-identical across processes.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class LowVolMeanReversion(Strategy):
    """Fade 48h-mean deviations only in compression (vol48<vol336) regimes."""

    def __init__(
        self,
        market: str = "AVAX-PERP",
        z_window: int = 48,      # SMA / std window for the z-score (hours)
        vol_fast: int = 48,      # short realized-vol window (hours)
        vol_slow: int = 336,     # long realized-vol window (hours)
        z_entry: float = 1.5,    # |z| to open a fade
        z_exit: float = 0.3,     # |z| to take profit
        max_hold: int = 72,      # hard time stop (hours)
        gross_frac: float = 0.50,
    ):
        self.market = market
        self.z_window = z_window
        self.vol_fast = vol_fast
        self.vol_slow = vol_slow
        self.z_entry = z_entry
        self.z_exit = z_exit
        self.max_hold = max_hold
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._entry_hour: int = -1
        self._side: int = 0  # +1 long, -1 short, 0 flat

    @property
    def name(self) -> str:
        return (
            f"LowVolMeanReversion({self.market},zw{self.z_window}h,"
            f"g[v{self.vol_fast}<v{self.vol_slow}],ze{self.z_entry:.2f},"
            f"zx{self.z_exit:.2f},H{self.max_hold}h)"
        )

    def reset(self) -> None:
        self._last_hour = None
        self._entry_hour = -1
        self._side = 0

    def _hourly_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 3600] = c.close
        return out

    def _features(self, seq: List[Candle], hour: int):
        """Return (z, gate_on) or None if not enough clean data."""
        need = self.vol_slow + 1
        grid = list(range(hour - need, hour + 1))  # incl. now
        dc = self._hourly_closes(seq)
        if any(h not in dc for h in grid):
            return None
        px = np.array([dc[h] for h in grid], dtype=float)
        if np.any(px <= 0):
            return None
        logr = np.diff(np.log(px))  # length == vol_slow

        win = px[-self.z_window:]
        mu = float(np.mean(win))
        sd = float(np.std(win))
        if sd <= 0.0:
            return None
        z = (px[-1] - mu) / sd

        vf = float(np.std(logr[-self.vol_fast:]))
        vs = float(np.std(logr[-self.vol_slow:]))
        if vf <= 0.0 or vs <= 0.0:
            return None
        gate_on = vf < vs
        return z, gate_on

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD
        self._last_hour = hour

        in_position = any(p.market == self.market for p in ctx.positions)
        feat = self._features(list(history) + [candle], hour)

        # ---- manage an open position ----
        if in_position and self._side != 0:
            held = hour - self._entry_hour
            exit_now = held >= self.max_hold
            if feat is not None:
                z, gate_on = feat
                if not gate_on:
                    exit_now = True
                elif abs(z) <= self.z_exit:
                    exit_now = True
                # mean crossed past the other side -> reversion done
                elif self._side == 1 and z >= 0.0:
                    exit_now = True
                elif self._side == -1 and z <= 0.0:
                    exit_now = True
            if exit_now:
                ctx.close_position(self.market)
                self._side = 0
                self._entry_hour = -1
            return Signal.HOLD

        # flat (or stale flag) -> look for an entry
        if feat is None:
            return Signal.HOLD
        z, gate_on = feat
        if not gate_on:
            return Signal.HOLD

        price = candle.close
        equity = ctx.account.equity
        if price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = self.gross_frac * equity
        if z >= self.z_entry:
            ctx.market_order(self.market, Side.SHORT, notional / price)
            self._side = -1
            self._entry_hour = hour
        elif z <= -self.z_entry:
            ctx.market_order(self.market, Side.LONG, notional / price)
            self._side = 1
            self._entry_hour = hour
        return Signal.HOLD
