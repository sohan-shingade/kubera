"""Symmetric short-horizon RSI-extreme reversion on a single liquid alt perp.

Hypothesis: on a liquid mid-cap alt perpetual, a run of same-direction hourly
closes drives the RSI to an extreme. Those extremes are the fingerprint of
leverage-driven overshoots (liquidation cascades + momentum-chasing perp flow),
not of new information, so price mean-reverts within ~1-2 days. Fade the extreme:
go long when RSI is oversold, short when overbought, exit when RSI returns to the
midline.

Mechanism / participants: a same-direction close cluster is manufactured by
leveraged retail longs/shorts piling in and by the exchange liquidation engine
dumping forced market orders in one direction. Capacity-constrained arbs / MMs
lean against it but cannot fully absorb the forced flow intraday (inventory
risk + funding tail), so the overshoot decays over the following day rather than
being arbitraged away instantly. RSI (a bounded gain/loss oscillator) is a
cleaner overshoot detector than raw momentum because it self-normalizes by the
recent up/down mix.

Why persists (behavioral + capacity): retail momentum-chasing and forced
liquidations are structural and recurring; the arbs that would flatten the
overshoot are inventory- and funding-constrained, so the reversion is paid
slowly rather than competed to zero.

Symmetric long/short via ctx.market_order so the strategy survives a regime
boundary (it conditions on a direction-agnostic extreme, not on price level or
trend). All statistics are TRAILING ONLY -- RSI over the trailing `period`
close-to-close deltas, no full-sample normalization, no look-ahead. Entries are
deterministic (fixed thresholds + midline exit + hard max-hold), so the bridge
reproduces bit-for-bit.

RSI uses simple-average smoothing (Cutler's RSI) for determinism.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class RsiExtremeReversion(Strategy):
    """Fade RSI extremes on one alt perp; exit at the RSI midline. Symmetric."""

    def __init__(
        self,
        period: int = 14,
        entry_low: float = 30.0,
        entry_high: float = 70.0,
        exit_mid: float = 50.0,
        max_hold: int = 48,
        capital_frac: float = 0.90,
    ):
        self.period = period
        self.entry_low = entry_low
        self.entry_high = entry_high
        self.exit_mid = exit_mid
        self.max_hold = max_hold
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"RsiExtremeReversion(p{self.period},"
            f"{self.entry_low:.0f}/{self.entry_high:.0f},x{self.exit_mid:.0f},"
            f"H{self.max_hold}h)"
        )

    def reset(self) -> None:
        self._side = 0        # -1 short, 0 flat, +1 long
        self._held = 0

    def _rsi(self, closes: np.ndarray) -> float:
        deltas = np.diff(closes[-(self.period + 1):])
        gains = deltas[deltas > 0].sum()
        losses = -deltas[deltas < 0].sum()
        if losses <= 0:
            return 100.0 if gains > 0 else 50.0
        rs = (gains / self.period) / (losses / self.period)
        return 100.0 - 100.0 / (1.0 + rs)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        if len(history) < self.period + 2:
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rsi = self._rsi(closes)

        # Manage an open position: exit on midline recovery or hard max-hold.
        if self._side != 0:
            self._held += 1
            exit_now = (
                (self._side == 1 and rsi >= self.exit_mid)
                or (self._side == -1 and rsi <= self.exit_mid)
                or (self._held >= self.max_hold)
            )
            if exit_now:
                ctx.close_position(candle.market)
                self._side = 0
                self._held = 0
            return Signal.HOLD

        # Flat: enter on an RSI extreme.
        target = 0
        if rsi <= self.entry_low:
            target = 1
        elif rsi >= self.entry_high:
            target = -1
        if target == 0:
            return Signal.HOLD

        size = (ctx.account.cash * self.capital_frac) / candle.close
        if size <= 0:
            return Signal.HOLD
        side = Side.LONG if target == 1 else Side.SHORT
        ctx.market_order(candle.market, side, size)
        self._side = target
        self._held = 0
        return Signal.HOLD
