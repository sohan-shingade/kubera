"""Dollar-neutral ARB/AVAX log-spread reversion (rolling hedge ratio).

ARB and AVAX are both mid-cap alt perps that share a dominant crypto-beta
factor. Their log-price ratio (AVAX vs a rolling-beta hedge of ARB) drifts
on idiosyncratic, capacity-limited flow — a single-name liquidation, a chain
narrative, a listing/airdrop — and then reverts as relative-value desks
(Wintermute/GSR-style stat-arb) close the dislocation over the next 1-2 days.
We hold a beta-hedged, dollar-neutral spread position whenever the spread is
> z_entry sigma from its trailing mean, exiting on mean-touch or a time stop.

Rolling beta is re-estimated each bar by OLS of log(AVAX) on log(ARB) over
beta_window hours, so the hedge tracks the slowly-moving cross-beta rather
than assuming a fixed 1:1 ratio. Construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class ArbAvaxSpreadReversion(Strategy):
    """Long bottom / short top of the rolling-beta AVAX-vs-ARB log spread."""

    A = "ARB-PERP"   # hedge leg (independent var in the OLS)
    B = "AVAX-PERP"  # primary spread leg (dependent var)

    def __init__(
        self,
        beta_window: int = 168,
        z_window: int = 168,
        z_entry: float = 2.0,
        hold_hours: int = 48,
        gross_frac: float = 0.50,
    ):
        self.beta_window = beta_window
        self.z_window = z_window
        self.z_entry = z_entry
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._side: int = 0           # +1 long spread, -1 short spread, 0 flat
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"ArbAvaxSpreadReversion(bw{self.beta_window},zw{self.z_window},"
            f"z{self.z_entry:.1f},h{self.hold_hours})"
        )

    def reset(self) -> None:
        self._side = 0
        self._entry_ts = None

    # --- helpers ---

    def _aligned_logs(self, ctx, n: int):
        """Return (logA, logB) numpy arrays of equal length aligned by recency."""
        ca = ctx.get_candles(self.A, lookback=n)
        cb = ctx.get_candles(self.B, lookback=n)
        if not ca or not cb:
            return None, None
        # Align on shared timestamps to be robust to a stale non-primary tail.
        da = {c.ts: c.close for c in ca if c.close and c.close > 0}
        db = {c.ts: c.close for c in cb if c.close and c.close > 0}
        common = sorted(set(da) & set(db))
        if len(common) < max(self.beta_window, self.z_window) + 5:
            return None, None
        la = np.log(np.array([da[t] for t in common], dtype=float))
        lb = np.log(np.array([db[t] for t in common], dtype=float))
        return la, lb

    def _close_all(self, ctx) -> None:
        for pos in list(ctx.positions):
            ctx.close_position(pos.market)
        self._side = 0
        self._entry_ts = None

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        need = max(self.beta_window, self.z_window) + 10
        la, lb = self._aligned_logs(ctx, need)
        if la is None:
            return Signal.HOLD

        # Rolling OLS beta of log(B) on log(A) over the most recent beta_window.
        xa = la[-self.beta_window:]
        xb = lb[-self.beta_window:]
        vx = float(np.var(xa))
        if vx <= 0.0:
            return Signal.HOLD
        beta = float(np.cov(xa, xb)[0, 1] / vx)
        if not np.isfinite(beta) or beta <= 0.0:
            return Signal.HOLD

        spread_series = lb[-self.z_window:] - beta * la[-self.z_window:]
        mu = float(spread_series.mean())
        sd = float(spread_series.std())
        if sd <= 0.0:
            return Signal.HOLD
        spread_now = float(lb[-1] - beta * la[-1])
        z = (spread_now - mu) / sd
        ts = candle.ts

        # --- manage an open position ---
        if self._side != 0:
            timed_out = (
                self._entry_ts is not None
                and ts - self._entry_ts >= self.hold_hours * 3600
            )
            reverted = (self._side == 1 and z >= 0.0) or (self._side == -1 and z <= 0.0)
            if timed_out or reverted:
                self._close_all(ctx)
            return Signal.HOLD

        # --- flat: look for an entry ---
        if abs(z) < self.z_entry:
            return Signal.HOLD

        equity = ctx.account.equity
        pa = float(np.exp(la[-1]))
        pb = float(np.exp(lb[-1]))
        if pa <= 0 or pb <= 0 or equity <= 0:
            return Signal.HOLD

        # Dollar split so gross = gross_frac*equity, hedge ratio beta:1 (A:B notional).
        gross = self.gross_frac * equity
        notional_b = gross / (1.0 + beta)
        notional_a = beta * notional_b

        if z > self.z_entry:
            # spread rich -> short spread: short B, long A
            ctx.market_order(self.B, Side.SHORT, notional_b / pb)
            ctx.market_order(self.A, Side.LONG, notional_a / pa)
            self._side = -1
        else:
            # spread cheap -> long spread: long B, short A
            ctx.market_order(self.B, Side.LONG, notional_b / pb)
            ctx.market_order(self.A, Side.SHORT, notional_a / pa)
            self._side = 1
        self._entry_ts = ts
        return Signal.HOLD
