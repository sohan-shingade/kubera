"""ETH/BTC relative-momentum (cross-asset trend), single-leg ETH.

When ETH has been OUT-performing BTC (ratio z high), stay long ETH; when
under-performing (z low), short ETH. Hysteresis band cuts turnover. BTC read
cross-market; only ETH traded."""

from collections import deque
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthBtcRelMomentum(Strategy):
    """ETH/BTC ratio momentum, single-leg ETH (long-short)."""

    def __init__(self, lookback: int = 336, entry_z: float = 1.0,
                 exit_z: float = 0.25, btc_market: str = "BTC-PERP",
                 capital_frac: float = 0.95):
        self.lookback = lookback
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.btc_market = btc_market
        self.capital_frac = capital_frac
        self._ratios: deque = deque(maxlen=lookback)
        self._target = 0

    @property
    def name(self) -> str:
        return f"EthBtcRelMomentum(L{self.lookback}h,z{self.entry_z})"

    def reset(self) -> None:
        self._ratios = deque(maxlen=self.lookback)
        self._target = 0

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        bars = ctx.get_candles(self.btc_market, lookback=1)
        if not bars:
            return Signal.HOLD
        btc = float(bars[-1].close)
        if btc <= 0 or candle.close <= 0:
            return Signal.HOLD

        ratio = float(np.log(candle.close) - np.log(btc))
        self._ratios.append(ratio)
        if len(self._ratios) < self.lookback:
            return Signal.HOLD

        arr = np.asarray(self._ratios, dtype=float)
        sd = float(arr.std())
        if sd <= 1e-12:
            return Signal.HOLD
        z = (ratio - float(arr.mean())) / sd

        prev = self._target
        if z >= self.entry_z:
            self._target = 1            # ETH outperforming -> stay long ETH
        elif z <= -self.entry_z:
            self._target = -1           # ETH underperforming -> short ETH
        elif abs(z) <= self.exit_z:
            self._target = 0
        else:
            self._target = prev

        if self._target == prev:
            return Signal.HOLD

        for pos in ctx.positions:
            if pos.market == candle.market:
                ctx.close_position(candle.market)
                break
        if self._target != 0:
            size = (float(ctx.account.equity) * self.capital_frac) / float(candle.close)
            if size > 0:
                side = Side.LONG if self._target == 1 else Side.SHORT
                ctx.market_order(candle.market, side, size)
        return Signal.HOLD
