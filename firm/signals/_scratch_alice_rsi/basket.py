from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltTrendBasket(Strategy):
    MARKETS = ["LINK-PERP", "OP-PERP", "INJ-PERP", "ARB-PERP",
               "XRP-PERP", "SUI-PERP", "SEI-PERP", "BNB-PERP"]

    def __init__(self, lookback: int = 336, vol_lb: int = 168,
                 target_vol: float = 0.01, cap: float = 0.95):
        self.lookback = lookback
        self.vol_lb = vol_lb
        self.target_vol = target_vol
        self.cap = cap
        self.reset()

    @property
    def name(self) -> str:
        return f"AltTrendBasket(N{len(self.MARKETS)},L{self.lookback}h,vt{self.target_vol})"

    def reset(self) -> None:
        self._side = {m: 0 for m in self.MARKETS}

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = self.lookback + self.vol_lb + 2
        per = 1.0 / len(self.MARKETS)
        for m in self.MARKETS:
            ch = ctx.get_candles(m, lookback=need)
            if ch is None or len(ch) < need:
                continue
            closes = np.array([c.close for c in ch], dtype=float)
            r = np.log(closes[-1] / closes[-1 - self.lookback])
            target = 1 if r > 0 else -1
            if target == self._side[m]:
                continue
            rets = np.diff(np.log(closes[-(self.vol_lb + 1):]))
            rv = rets.std()
            if rv <= 0:
                continue
            scale = min(self.cap, self.target_vol / rv)
            if self._side[m] != 0:
                ctx.close_position(m)
            px = closes[-1]
            size = (ctx.account.equity * per * scale) / px
            if size <= 0:
                self._side[m] = 0
                continue
            ctx.market_order(m, Side.LONG if target == 1 else Side.SHORT, size)
            self._side[m] = target
        return Signal.HOLD
