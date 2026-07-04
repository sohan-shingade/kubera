"""BtcFundingZFade — fade Hyperliquid BTC-PERP funding-LEVEL z-score extremes.

Hypothesis (single-market, BTC-PERP / Hyperliquid, hourly bars, both-sides):

When the current Hyperliquid hourly funding rate is extremely high relative to
its OWN trailing distribution (z = (rate - mean)/std over a trailing window),
leveraged longs are over-crowded; BTC-PERP reverts DOWN over the following hours
as basis-arb desks expand the short-perp leg at the next funding settlements.
Symmetric on the downside (crowded shorts -> revert up). This is the funding
LEVEL z-score fade (NOT the 24h-168h slope, which is mined-out / sign-flipping
on BTC) — the documented one durable BTC funding edge.

Direction (FADE the level extreme):
  * z > +enter_z  (funding richly high = longs crowded):  SHORT
  * z < -enter_z  (funding deeply low = shorts crowded):  LONG
  * exit when |z| < exit_z (reverts toward neutral) OR opposite extreme (flip).

Hysteresis (enter band wider than exit band) keeps the position in a regime and
makes fills deterministic for bridge reproducibility.

Mechanism (named participants / frictions):
  * HL funding settles hourly. Wintermute / Cumberland / GSR / Galaxy run
    delta-neutral BTC-PERP inventory earning funding on the long-perp leg. When
    the hourly rate spikes >~2 trailing-sigma above its 1-2 week mean, recent
    flow is net-leveraged-long; the cohort expands the short-perp leg at the
    next settlement, pressuring BTC-PERP down over the following hours.
  * Frictions: (a) hourly funding cadence — hedge resizing at the cycle, not
    continuously; (b) per-desk BTC inventory caps bound how fast the dislocation
    closes, so predictive content persists hours; (c) symmetric — BTC-PERP is
    deep enough on HL for both sides.

Imports: flint, typing only (within the Flint whitelist).
"""
from __future__ import annotations

from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_BTC = "BTC-PERP"


class BtcFundingZFade(Strategy):
    """Fade BTC-PERP against the funding-LEVEL z-score (HL hourly funding)."""

    def __init__(
        self,
        window_h: int = 168,
        enter_z: float = 1.5,
        exit_z: float = 0.5,
        position_size_pct: float = 0.9,
    ) -> None:
        self.window_h = int(window_h)
        self.enter_z = float(enter_z)
        self.exit_z = float(exit_z)
        self.position_size_pct = float(position_size_pct)
        self._current_side: Optional[Side] = None
        self._last_eval_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcFundingZFade("
            f"w{self.window_h}h,ez{self.enter_z:.1f},xz{self.exit_z:.1f})"
        )

    def reset(self) -> None:
        self._current_side = None
        self._last_eval_ts = None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None or candle.market != _BTC:
            return Signal.HOLD

        ts = int(candle.ts)
        # Bridge dedupe — skip duplicate-venue repeats at the same ts.
        if self._last_eval_ts is not None and ts == self._last_eval_ts:
            return Signal.HOLD
        self._last_eval_ts = ts

        raw_rates = ctx.get_funding_rates(_BTC, lookback=self.window_h * 4)
        if not raw_rates:
            return Signal.HOLD

        seen: set = set()
        rates_sorted: list = []
        for tup in raw_rates:
            if not tup or len(tup) < 2:
                continue
            rts = int(tup[0])
            r = float(tup[1])
            if rts in seen:
                continue
            seen.add(rts)
            rates_sorted.append((rts, r))

        if len(rates_sorted) < self.window_h:
            return Signal.HOLD

        window = [r for _, r in rates_sorted[-self.window_h :]]
        n = len(window)
        mean = sum(window) / float(n)
        var = sum((r - mean) ** 2 for r in window) / float(n)
        std = var ** 0.5
        if std <= 0.0:
            return Signal.HOLD

        cur = window[-1]
        z = (cur - mean) / std

        # Desired side from the level extreme (FADE).
        if z >= self.enter_z:
            target_side: Optional[Side] = Side.LONG
        elif z <= -self.enter_z:
            target_side = Side.SHORT
        else:
            target_side = None

        # If currently held: keep while still beyond the exit band on the held
        # side; flip on opposite extreme; otherwise close on reversion to neutral.
        if self._current_side is not None:
            if self._current_side == Side.SHORT:
                if z <= -self.enter_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    # fall through to re-enter LONG below
                elif z < self.exit_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    return Signal.HOLD
                else:
                    return Signal.HOLD
            else:  # held LONG
                if z >= self.enter_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    # fall through to re-enter SHORT below
                elif z > -self.exit_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    return Signal.HOLD
                else:
                    return Signal.HOLD

        # Currently flat: enter if there is a target side.
        if target_side is None:
            return Signal.HOLD

        btc_close = float(candle.close)
        if btc_close <= 0.0:
            return Signal.HOLD

        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 10_000.0
        size = (float(equity) * self.position_size_pct) / btc_close
        if size <= 0:
            return Signal.HOLD

        ctx.market_order(_BTC, target_side, size)
        self._current_side = target_side
        return Signal.HOLD
