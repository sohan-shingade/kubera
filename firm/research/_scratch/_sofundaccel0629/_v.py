"""Volatility-shock continuation on DOGE-PERP (liquidation-cascade follow-through).

Mechanism (one sentence): when a single hourly bar's high-low range is an extreme
(>3 sigma) outlier versus its trailing 168h distribution, that bar is a forced-flow
event -- a liquidation cascade or a one-sided de-risking flush -- and the intrabar
direction CONTINUES over the next several hours rather than reverting, because the
cascade's margin-call chain and the trend-following CTAs that pile into the break
are not arbitraged away within one hold window.

Why this is NOT just TSMOM: the trigger is a microstructure shock (an extreme single-
bar range z-score), not a trailing-return trend filter. The strategy is FLAT the vast
majority of the time and only takes a directional bet in the hours immediately after a
forced-flow event. It fires ~100-160 times/year, holds 6h, then flattens. There is no
moving-average crossover, no return-lookback sign, no always-on exposure.

Friction / participant: the liquidation engine sweeps stops in a chain; the surviving
side's price impact persists because the natural counterparty (a basis/RV desk that
would absorb the flow) is capacity-constrained intra-cascade and only rebuilds inventory
over hours. Trend CTAs add fuel on the break. Edge persists because each cascade is a
fresh, capacity-bounded event -- you cannot pre-position for it, so the impact is real.

Persistence class: informational/capacity -- the shock is unforecastable ex-ante and the
absorbing capital is bounded per-event.

All statistics are TRAILING ONLY (rolling mean/std of range over a fixed 168h window
ending at the prior bar). The trigger reads history[:-1] semantics by using only bars
strictly before the current one for the trailing distribution; the current bar's own
range and direction define the entry. No full-sample normalization, no look-ahead.

Reproducibility: entries are deterministic functions of trailing stats; the hold is a
fixed integer bar counter; turnover is low (<=2x per event), so fills are bit-stable on
the Rust path.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class DogeVolShockContinuation(Strategy):
    """DOGE hourly range-shock (>z) intrabar-direction continuation, fixed 6h hold."""

    MARKET = "DOGE-PERP"

    def __init__(
        self,
        rng_window: int = 168,   # trailing hours for the range z-score distribution
        z_thresh: float = 3.0,   # how extreme the bar's range must be to fire
        hold_bars: int = 8,      # hours to hold the continuation bet
        gross_frac: float = 0.35,  # fraction of equity deployed when in a position
    ):
        self.rng_window = rng_window
        self.z_thresh = z_thresh
        self.hold_bars = hold_bars
        self.gross_frac = gross_frac
        self._hold_left = 0   # bars remaining in the current position
        self._dir = 0         # +1 long, -1 short, 0 flat

    @property
    def name(self) -> str:
        return (
            f"DogeVolShockContinuation(rng{self.rng_window}h,"
            f"z{self.z_thresh:.1f},hold{self.hold_bars}h,gf{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._hold_left = 0
        self._dir = 0

    def _flatten(self, ctx) -> None:
        if ctx is not None and self._dir != 0:
            ctx.close_position(self.MARKET)
        self._dir = 0
        self._hold_left = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # ---- 1. Manage an open position: tick the hold counter, exit on expiry ----
        if self._dir != 0:
            self._hold_left -= 1
            if self._hold_left <= 0:
                self._flatten(ctx)
            # While holding (or on the exit bar) we never stack a new entry.
            return Signal.HOLD

        # ---- 2. Flat: look for a fresh shock trigger ----
        # Need rng_window prior bars PLUS the current bar.
        need = self.rng_window + 1
        if history is None or len(history) < need:
            return Signal.HOLD

        # history[-1] is the current candle (Flint convention). The trailing
        # distribution uses ONLY strictly-prior bars -> no look-ahead.
        cur = history[-1]
        prior = history[-1 - self.rng_window:-1]  # exactly rng_window bars before current
        if len(prior) < self.rng_window:
            return Signal.HOLD

        opens = np.array([c.open for c in prior], dtype=float)
        highs = np.array([c.high for c in prior], dtype=float)
        lows = np.array([c.low for c in prior], dtype=float)
        if np.any(opens <= 0):
            return Signal.HOLD
        prior_rng = (highs - lows) / opens
        mu = float(prior_rng.mean())
        sd = float(prior_rng.std())
        if sd <= 0:
            return Signal.HOLD

        if cur.open <= 0:
            return Signal.HOLD
        cur_rng = (cur.high - cur.low) / cur.open
        z = (cur_rng - mu) / sd
        if z < self.z_thresh:
            return Signal.HOLD

        # Extreme-range bar: bet on continuation of its intrabar direction.
        bar_ret = (cur.close - cur.open)
        if bar_ret == 0:
            return Signal.HOLD
        direction = 1 if bar_ret > 0 else -1

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD
        px = float(cur.close)
        if px <= 0:
            return Signal.HOLD
        size = self.gross_frac * eq / px
        if size <= 0:
            return Signal.HOLD

        side = Side.LONG if direction > 0 else Side.SHORT
        ctx.market_order(self.MARKET, side, size)
        self._dir = direction
        self._hold_left = self.hold_bars
        return Signal.HOLD
