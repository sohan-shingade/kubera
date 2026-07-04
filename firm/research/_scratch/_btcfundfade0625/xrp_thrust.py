"""XRP single-bar thrust reversion (symmetric, hourly).

A single hourly bar whose return exceeds k times XRP's own trailing realized
volatility (168h) is the signature of a forced, price-insensitive flow spike on
the Hyperliquid XRP book: a liquidation print or a thin-book sweep that
overshoots fair value because XRP perp depth cannot absorb the marketable order
in one bar. The marginal forced participant is exhausted within the bar, so we
take the OTHER side and hold for a fixed 24h while passive liquidity (HLP,
dip/rip faders) restores the mid. Symmetric: fade up-thrusts short, down-thrusts
long. The threshold is vol-normalized (k*sigma), so one parameter spans XRP's
volatility regimes — no percent re-tuning.

Long-only would miss half the edge; XRP perp funding is collected on whichever
side we hold (a short into an up-thrust receives funding when funding is
positive). Headline Sharpe is net of 5bp taker fees AND funding.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class XrpThrustReversion(Strategy):
    """Fade a single >k-sigma hourly thrust on XRP-PERP; timed 24h exit."""

    PRIMARY = "XRP-PERP"

    def __init__(
        self,
        vol_window: int = 168,   # hours of hourly returns for the sigma estimate
        k: float = 3.5,          # thrust = |last-bar return| > k * sigma
        hold: int = 24,          # hours to hold the fade
        gross_frac: float = 0.50,
    ):
        self.vol_window = vol_window
        self.k = k
        self.hold = hold
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1
        self._side: int = 0

    @property
    def name(self) -> str:
        return (
            f"XrpThrustReversion(k{self.k:.1f}sig,H{self.hold}h,"
            f"vw{self.vol_window})"
        )

    def reset(self) -> None:
        self._last_hour = None
        self._hold_until = -1
        self._side = 0

    def _hourly_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 3600] = c.close
        return out

    def _thrust(self, history: List[Candle], current_hour: int) -> int:
        """Return +1 (down-thrust -> go long), -1 (up-thrust -> go short), 0 none."""
        need = self.vol_window + 2
        grid = list(range(current_hour - need, current_hour + 1))
        dc = self._hourly_closes(history)
        if any(h not in dc for h in grid):
            return 0
        px = np.array([dc[h] for h in grid], dtype=float)
        if np.any(px <= 0):
            return 0
        logr = np.diff(np.log(px))
        if logr.size < self.vol_window + 1:
            return 0
        sigma = float(np.std(logr[-self.vol_window - 1:-1]))  # exclude the current bar
        if sigma <= 0.0:
            return 0
        last = float(logr[-1])  # most recent completed bar return
        z = last / sigma
        if z > self.k:
            return -1
        if z < -self.k:
            return 1
        return 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD
        self._last_hour = hour

        in_position = any(p.market == self.PRIMARY for p in ctx.positions)

        # inside the timed hold -> keep the fade
        if hour <= self._hold_until:
            return Signal.HOLD

        # hold expired -> flatten before scouting a fresh thrust
        if in_position:
            ctx.close_position(self.PRIMARY)
            self._side = 0

        seq = list(history) + [candle]
        side = self._thrust(seq, current_hour=hour)
        if side == 0:
            return Signal.HOLD

        price = candle.close
        equity = ctx.account.equity
        if price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = self.gross_frac * equity
        ctx.market_order(
            self.PRIMARY, Side.LONG if side > 0 else Side.SHORT, notional / price
        )
        self._side = side
        self._hold_until = hour + self.hold - 1
        return Signal.HOLD
