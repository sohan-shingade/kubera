"""BTC perpetual funding-extreme reversion (fade + aligned carry).

Fade trailing funding-rate z-score on BTC-PERP: short when funding is richly
positive (crowded longs overpay; short also *receives* the funding), long when
richly negative. Hysteresis exit (|z| back inside exit_z) keeps fills
deterministic and the book continuously deployed between extremes.

Declared multi-market ("BTC-PERP, ETH-PERP") only to force Flint's Python engine
path so ctx funding is readable; ETH is never traded.
"""

from statistics import mean, pstdev
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcFundingExtremeFade(Strategy):
    """Fade BTC funding-rate extremes (z-score) and collect aligned carry."""

    def __init__(
        self,
        lookback: int = 336,
        entry_z: float = 1.0,
        exit_z: float = 0.3,
        size_frac: float = 0.95,
        market: str = "BTC-PERP",
    ):
        self.lookback = lookback
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.size_frac = size_frac
        self.market = market

    @property
    def name(self) -> str:
        return f"BtcFundingExtremeFade(lb{self.lookback}h,ze{self.entry_z},zx{self.exit_z})"

    def reset(self) -> None:
        # No carried Python state: target is recomputed from ctx each bar.
        pass

    def _current_side(self, ctx) -> Optional[Side]:
        for p in ctx.positions:
            if p.market == self.market and p.size != 0:
                return p.side
        return None

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        rates = ctx.get_funding_rates(self.market, lookback=self.lookback + 1)
        if len(rates) < self.lookback:
            return Signal.HOLD

        vals = [r for _, r in rates]
        latest = vals[-1]
        m = mean(vals)
        s = pstdev(vals)
        if s <= 0.0:
            return Signal.HOLD
        z = (latest - m) / s

        cur = self._current_side(ctx)

        # Target side from the funding z-score with hysteresis.
        if z >= self.entry_z:
            target = Side.SHORT          # crowded longs -> fade short, receive funding
        elif z <= -self.entry_z:
            target = Side.LONG           # crowded shorts -> fade long, receive funding
        elif abs(z) <= self.exit_z:
            target = None                # reverted to neutral -> flat
        else:
            target = cur                 # in the hysteresis band -> hold whatever we have

        if target == cur:
            return Signal.HOLD

        # Flip / open / close as needed.
        if cur is not None:
            ctx.close_position(self.market)
        if target is not None:
            size = (ctx.account.equity * self.size_frac) / candle.close
            if size > 0:
                ctx.market_order(self.market, target, size)
        return Signal.HOLD
