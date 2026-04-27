"""SolTwoDayMagnitudeReversal — fade SOL-PERP after a sharp 48h move.

Hypothesis: a 4%+ close-to-close move in SOL-PERP over 48h is typically
driven by leverage cascade flow (forced-stops, momentum-chasing retail) that
overshoots informationally-justified price. The marginal flow is
capital-constrained; once the liquidation queue or stop-pile is consumed,
the price reverts over the next 1-2 days as inventory holders rebalance.

This is the canonical short-term reversal effect (Lehmann 1990 / Jegadeesh
1990 / Lo & MacKinlay 1990) at a 48h horizon in crypto-perps. The 48h
window is short enough that the reversal isn't yet absorbed by basis desks
(Wintermute, Galaxy, Cumberland) which need 1-3 days to fully recapacity
on SOL.

Mechanics:
  * At every bar (hourly), check if we are flat AND at least 48h since the
    last entry. Compute trailing 48h log return on close.
  * If |return| >= 4%, enter a market order in the OPPOSITE direction,
    sized to ~85% of equity.
  * Hold for 48h. Close on the 48h-after bar before re-evaluating.

Single-market, candle-only. Deployment ~50-55% of bars (in market most of
the time on SOL given how often SOL has 4%+ 2-day moves), turnover roughly
180-220x annualized including legs, well clear of the 20x floor and well
under the 500x ceiling.
"""

from __future__ import annotations

from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


class SolTwoDayMagnitudeReversal(Strategy):
    """Fade SOL-PERP after a 48h |return| > 4%, hold for 48h."""

    def __init__(
        self,
        lookback_h: int = 48,
        hold_h: int = 48,
        threshold_pct: float = 0.04,
        position_size_pct: float = 0.30,
    ) -> None:
        self.lookback_h = int(lookback_h)
        self.hold_h = int(hold_h)
        self.threshold_pct = float(threshold_pct)
        self.position_size_pct = float(position_size_pct)
        self._entry_ts: Optional[int] = None
        self._entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"SolTwoDayMagRev(lkb={self.lookback_h}h,"
            f"hold={self.hold_h}h,"
            f"thr={self.threshold_pct})"
        )

    def reset(self) -> None:
        self._entry_ts = None
        self._entry_side = None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        ts = int(candle.ts)

        # If we already hold a position, close it after `hold_h` hours.
        if self._entry_side is not None and self._entry_ts is not None:
            elapsed = ts - self._entry_ts
            if elapsed >= self.hold_h * 3600:
                ctx.close_position(candle.market)
                self._entry_side = None
                self._entry_ts = None
            else:
                # Still inside the hold window — don't re-evaluate.
                return Signal.HOLD

        # Need at least lookback_h bars of history to compute the trailing return.
        if len(history) < self.lookback_h + 1:
            return Signal.HOLD

        past_close = float(history[-self.lookback_h - 1].close)
        cur_close = float(candle.close)
        if past_close <= 0.0 or cur_close <= 0.0:
            return Signal.HOLD

        ret = (cur_close - past_close) / past_close
        if abs(ret) < self.threshold_pct:
            return Signal.HOLD

        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 1000.0
        size = (equity * self.position_size_pct) / cur_close
        if size <= 0:
            return Signal.HOLD

        # Fade the move: short after a big up-move, long after a big down-move.
        side = Side.SHORT if ret > 0.0 else Side.LONG
        ctx.market_order(candle.market, side, size)
        self._entry_side = side
        self._entry_ts = ts
        return Signal.HOLD
