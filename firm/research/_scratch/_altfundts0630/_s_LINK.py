"""Funding term-structure reversal: fade price when SHORT-window funding spikes
above its LONG-window mean (fresh crowding), single-market funding as signal."""
from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingTermStructureReversal(Strategy):
    EXEC_MARKET = "LINK-PERP"

    def __init__(self, short_h=24, long_h=336, z_entry=1.5, hold_h=24,
                 rebalance_h=4, target_frac=0.30):
        self.short_h = short_h
        self.long_h = long_h
        self.z_entry = z_entry
        self.hold_h = hold_h
        self.rebalance_h = rebalance_h
        self.target_frac = target_frac
        self._i = 0
        self._hold_left = 0
        self._side = 0

    @property
    def name(self):
        return (f"FundTSRev({self.EXEC_MARKET},s{self.short_h}h,l{self.long_h}h,"
                f"z{self.z_entry},H{self.hold_h}h)")

    def reset(self):
        self._i = 0
        self._hold_left = 0
        self._side = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1

        # timed exit
        if self._side != 0:
            self._hold_left -= 1
            if self._hold_left <= 0:
                ctx.close_position(self.EXEC_MARKET)
                self._side = 0

        if i % self.rebalance_h != 0:
            return Signal.HOLD

        funding = ctx.get_funding_rates(self.EXEC_MARKET, lookback=self.long_h + 2)
        if funding is None or len(funding) < self.long_h:
            return Signal.HOLD
        f = np.array([x[1] for x in funding[-self.long_h:]], dtype=float)
        sf = float(np.mean(f[-self.short_h:]))           # short-window funding mean
        lf = float(np.mean(f))                           # long-window funding mean
        dev = sf - lf                                    # term-structure deviation
        sd = float(np.std(f))
        if sd <= 0:
            return Signal.HOLD
        z = dev / sd

        # fresh crowding up (z>+) -> longs paying up -> fade short; z<- -> fade long
        if self._side == 0:
            if z > self.z_entry:
                self._open(-1, candle.close, ctx)
            elif z < -self.z_entry:
                self._open(+1, candle.close, ctx)
        return Signal.HOLD

    def _open(self, side, price, ctx):
        if price <= 0:
            return
        eq = ctx.account.equity
        if eq <= 0:
            return
        size = self.target_frac * eq / price
        if size <= 0:
            return
        ctx.market_order(self.EXEC_MARKET, Side.LONG if side > 0 else Side.SHORT, size)
        self._side = side
        self._hold_left = self.hold_h
