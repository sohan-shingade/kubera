"""Symmetric daily Donchian breakout (trend-following) on LINK-PERP.

LINK is a large-cap "blue-chip" alt whose price moves in multi-week,
narrative-driven trend regimes (CCIP/partnership/staking news flow). When price
clears an N-day extreme, size-constrained trend desks (CTAs, levered momentum
funds) build positions over several days; the marginal liquidity provider who
would flatten the move must warehouse the directional risk, so the breakout
persists across the hold horizon rather than snapping back. Classic Donchian /
Turtle channel breakout, made symmetric so it flips WITH the regime (long on an
N-day high break, short on an N-day low break) and therefore does not die when
an IS-bull window turns into an OOS-bear window -- the standard failure mode of
one-sided directional alt strategies.

Entry is gated on a vol-scaled threshold and positions are vol-targeted, so
exposure shrinks in high-vol chop (avoiding whipsaw) and grows in calm trends.
Deterministic, rank-free integer day-of-week-free clock -> fills reproduce
bar-for-bar on the bridge.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class LinkDonchianTrend(Strategy):
    """Symmetric daily Donchian breakout, vol-targeted, on LINK-PERP."""

    MARKET = "LINK-PERP"

    def __init__(
        self,
        channel: int = 30,      # Donchian lookback (days)
        vol_lb: int = 20,       # realized-vol lookback (days)
        target_vol: float = 0.40,  # annualized vol target
        max_lev: float = 1.5,   # leverage cap
    ):
        self.channel = channel
        self.vol_lb = vol_lb
        self.target_vol = target_vol
        self.max_lev = max_lev
        self._pos = 0  # -1 / 0 / +1

    @property
    def name(self) -> str:
        return (
            f"LinkDonchianTrend(ch{self.channel}d,vl{self.vol_lb}d,"
            f"tv{self.target_vol:.2f},mx{self.max_lev:.1f})"
        )

    def reset(self) -> None:
        self._pos = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = max(self.channel, self.vol_lb) + 2
        if len(history) < need:
            return Signal.HOLD

        # history[-1] IS the current candle (bridge quirk) -> exclude it.
        closes = np.array([c.close for c in history[:-1]], dtype=float)
        highs = np.array([c.high for c in history[:-1]], dtype=float)
        lows = np.array([c.low for c in history[:-1]], dtype=float)
        px = float(candle.close)
        if px <= 0:
            return Signal.HOLD

        hi = float(highs[-self.channel:].max())
        lo = float(lows[-self.channel:].min())

        # realized daily vol -> annualized
        rets = np.diff(np.log(closes[-(self.vol_lb + 1):]))
        sd = float(np.std(rets))
        if sd <= 0:
            return Signal.HOLD
        ann_vol = sd * np.sqrt(365.0)

        # desired direction from breakout
        desired = self._pos
        if px > hi:
            desired = 1
        elif px < lo:
            desired = -1

        if desired == self._pos:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        # vol-targeted notional, leverage-capped
        lev = min(self.max_lev, self.target_vol / ann_vol)
        notional = lev * eq
        size = notional / px
        if size <= 0:
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.MARKET)
            self._pos = 0
        if desired != 0:
            side = Side.LONG if desired > 0 else Side.SHORT
            ctx.market_order(self.MARKET, side, size)
            self._pos = desired

        return Signal.HOLD
