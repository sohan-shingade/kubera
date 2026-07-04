"""BTC funding-extreme fade with carry collection.

When BTC-PERP hourly funding (smoothed over S hours) sits multiple sigmas away
from its trailing 60-day baseline, the levered crowd is one-sided. Position
against the crowd: the trade receives the extreme funding every hour while
held (carry) and earns the positioning-unwind drift. Exit when funding
normalizes (|z| < 0.25). One position at a time, equity-notional, no leverage.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcFundingExtremeFade(Strategy):
    """Fade multi-sigma BTC funding extremes; collect carry until normalized."""

    MARKET = "BTC-PERP"
    BASELINE_HOURS = 1440  # 60d trailing funding distribution
    EXIT_Z = 0.25

    def __init__(self, z_threshold: float = 2.0, smooth_hours: int = 24):
        self.z_threshold = z_threshold
        self.smooth_hours = smooth_hours

    @property
    def name(self) -> str:
        return f"BtcFundingExtremeFade(z{self.z_threshold},s{self.smooth_hours}h)"

    def reset(self) -> None:
        pass

    def _funding_z(self, ctx) -> Optional[float]:
        need = self.BASELINE_HOURS + self.smooth_hours
        rates = ctx.get_funding_rates(self.MARKET, lookback=need)
        if not rates or len(rates) < need:
            return None
        vals = np.array([r[1] for r in rates], dtype=float)
        recent = vals[-self.smooth_hours :]
        base = vals[: -self.smooth_hours]
        sd = float(np.std(base))
        if sd <= 0:
            return None
        return float((recent.mean() - base.mean()) / sd)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        z = self._funding_z(ctx)
        if z is None:
            return Signal.HOLD

        side = None
        for pos in list(ctx.positions):
            if pos.market == self.MARKET:
                side = pos.side
                break

        if side is not None:
            # Exit when funding normalizes or flips to the opposite extreme.
            normalized = abs(z) < self.EXIT_Z
            flipped = (side == Side.SHORT and z <= -self.z_threshold) or (
                side == Side.LONG and z >= self.z_threshold
            )
            if normalized or flipped:
                ctx.close_position(self.MARKET)
            return Signal.HOLD

        if z >= self.z_threshold or z <= -self.z_threshold:
            price = candle.close
            if price <= 0:
                return Signal.HOLD
            size = ctx.account.equity / price
            if size <= 0:
                return Signal.HOLD
            order_side = Side.SHORT if z > 0 else Side.LONG
            ctx.market_order(self.MARKET, order_side, size)
        return Signal.HOLD
