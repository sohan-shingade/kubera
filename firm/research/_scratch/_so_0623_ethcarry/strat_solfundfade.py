"""SOL funding-extreme reversion: fade crowded positioning signalled by funding z-score."""
from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolFundingFade(Strategy):
    """Short SOL when trailing funding z is very high (crowded longs), long when very low."""

    def __init__(self, z_lb: int = 168, z_entry: float = 2.0, hold: int = 24,
                 market: str = "SOL-PERP"):
        self.z_lb = z_lb
        self.z_entry = z_entry
        self.hold = hold
        self.market = market
        self._pos = 0
        self._bars = 0

    @property
    def name(self) -> str:
        return f"SolFundingFade(zl{self.z_lb},z{self.z_entry},h{self.hold})"

    def reset(self) -> None:
        self._pos = 0
        self._bars = 0

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        fr = ctx.get_funding_rates(self.market, lookback=self.z_lb + 5)
        if fr is None or len(fr) < self.z_lb + 2:
            return Signal.HOLD
        rates = np.array([r[1] for r in fr], dtype=float)
        window = rates[-self.z_lb:]
        cur = rates[-1]
        mu = window[:-1].mean()
        sd = window[:-1].std()
        if sd <= 0:
            return Signal.HOLD
        z = (cur - mu) / sd

        if self._pos != 0:
            self._bars += 1

        target = 0
        if z >= self.z_entry:
            target = -1   # funding rich (crowded longs) -> short
        elif z <= -self.z_entry:
            target = 1    # funding deeply negative (crowded shorts) -> long

        if self._pos == 0:
            if target != 0:
                self._pos = target
                self._bars = 0
                side = Side.LONG if target == 1 else Side.SHORT
                ctx.market_order(self.market, side, 0.9)
            return Signal.HOLD
        else:
            if self._bars >= self.hold and target != self._pos:
                ctx.close_position(self.market)
                self._pos = 0
                self._bars = 0
            return Signal.HOLD
