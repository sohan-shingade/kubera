"""Continuous funding term-structure tilt: position proportional to -(short-vs-long
funding deviation), vol-targeted, always-deployed. Single-market funding signal."""
from typing import List, Optional
import numpy as np, math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingTSTilt(Strategy):
    EXEC_MARKET = "DOGE-PERP"

    def __init__(self, short_h=24, long_h=336, z_scale=1.5, rebalance_h=8,
                 vol_window_h=168, target_daily_vol=0.010, max_frac=1.0):
        self.short_h=short_h; self.long_h=long_h; self.z_scale=z_scale
        self.rebalance_h=rebalance_h; self.vol_window_h=vol_window_h
        self.target_daily_vol=target_daily_vol; self.max_frac=max_frac
        self._i=0; self._cur=0.0

    @property
    def name(self):
        return (f"FundTSTilt({self.EXEC_MARKET},s{self.short_h}h,l{self.long_h}h,"
                f"zs{self.z_scale},tv{self.target_daily_vol:.3f})")

    def reset(self):
        self._i=0; self._cur=0.0

    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        i=self._i; self._i=i+1
        if i % self.rebalance_h != 0: return Signal.HOLD
        funding=ctx.get_funding_rates(self.EXEC_MARKET, lookback=self.long_h+2)
        if funding is None or len(funding) < self.long_h: return Signal.HOLD
        f=np.array([x[1] for x in funding[-self.long_h:]],dtype=float)
        sf=float(np.mean(f[-self.short_h:])); lf=float(np.mean(f)); sd=float(np.std(f))
        if sd<=0: return Signal.HOLD
        z=(sf-lf)/sd
        tilt=max(-1.0,min(1.0, -z/self.z_scale))   # fade fresh crowding, continuous
        # vol target sizing from price returns
        need=self.vol_window_h+1
        if len(history)<need: return Signal.HOLD
        closes=[c.close for c in history[-need:]]
        rets=[math.log(b/a) for a,b in zip(closes[:-1],closes[1:]) if a>0 and b>0]
        if len(rets)<2: return Signal.HOLD
        m=sum(rets)/len(rets); vol=(sum((x-m)**2 for x in rets)/len(rets))**0.5
        if vol<=0: return Signal.HOLD
        scale=self.target_daily_vol/(vol*math.sqrt(24.0))
        target=max(-self.max_frac,min(self.max_frac, tilt*scale))
        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target, price, ctx):
        if price<=0: return
        cur=self._cur; eq=ctx.account.equity
        if eq<=0: return
        if (cur>0 and target<=0) or (cur<0 and target>=0):
            if cur!=0: ctx.close_position(self.EXEC_MARKET)
            self._cur=0.0; cur=0.0
        delta=target-cur
        if abs(delta)<1e-6: return
        size=abs(delta)*eq/price
        if size<=0: return
        ctx.market_order(self.EXEC_MARKET, Side.LONG if delta>0 else Side.SHORT, size)
        self._cur=target
