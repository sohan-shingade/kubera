from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class VolScaledTrend(Strategy):
    def __init__(self, lookback: int = 336, vol_lb: int = 168,
                 target_vol: float = 0.01, cap: float = 0.95, capital_frac: float = 1.0):
        self.lookback = lookback
        self.vol_lb = vol_lb
        self.target_vol = target_vol
        self.cap = cap
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return f"VolScaledTrend(L{self.lookback}h,vt{self.target_vol})"

    def reset(self) -> None:
        self._side = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = self.lookback + self.vol_lb + 2
        if len(history) < need:
            return Signal.HOLD
        closes = np.array([c.close for c in history], dtype=float)
        r = np.log(closes[-1] / closes[-1 - self.lookback])
        target = 1 if r > 0 else -1
        if target == self._side:
            return Signal.HOLD
        # sign flip -> re-position, vol-scaled at entry
        rets = np.diff(np.log(closes[-(self.vol_lb + 1):]))
        rv = rets.std()
        if rv <= 0:
            return Signal.HOLD
        scale = min(self.cap, self.target_vol / rv)
        if self._side != 0:
            ctx.close_position(candle.market)
        size = (ctx.account.cash * self.capital_frac * scale) / candle.close
        if size <= 0:
            self._side = 0
            return Signal.HOLD
        ctx.market_order(candle.market, Side.LONG if target == 1 else Side.SHORT, size)
        self._side = target
        return Signal.HOLD
