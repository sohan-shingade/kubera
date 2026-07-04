
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class AltVolScaledDonchian(Strategy):
    EXEC_MARKET = "INJ-PERP"
    def __init__(self, channel_h=168, hold_h=48, vol_window_h=168,
                 target_daily_vol=0.012, max_frac=1.0):
        self.channel_h=channel_h; self.hold_h=hold_h; self.vol_window_h=vol_window_h
        self.target_daily_vol=target_daily_vol; self.max_frac=max_frac
        self._i=0; self._entry_i=None; self._dir=0
    @property
    def name(self):
        return f"AltVolScaledDonchian({self.EXEC_MARKET},c{self.channel_h}h,h{self.hold_h}h,tv{self.target_daily_vol:.3f})"
    def reset(self):
        self._i=0; self._entry_i=None; self._dir=0
    def _vol(self,closes):
        rets=[]; 
        for a,b in zip(closes[:-1],closes[1:]):
            if a>0 and b>0: rets.append(math.log(b/a))
        if len(rets)<2: return None
        m=sum(rets)/len(rets)
        return (sum((x-m)**2 for x in rets)/len(rets))**0.5
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        i=self._i; self._i=i+1
        need=max(self.channel_h,self.vol_window_h)+2
        if len(history) < need: return Signal.HOLD
        # history INCLUDES current candle -> exclude it for the prior channel
        prior=history[:-1]
        highs=[c.high for c in prior[-self.channel_h:]]
        lows=[c.low for c in prior[-self.channel_h:]]
        closes=[c.close for c in prior[-(self.vol_window_h+1):]]
        px=candle.close
        if self._dir!=0 and self._entry_i is not None and (i-self._entry_i)>=self.hold_h:
            ctx.close_position(self.EXEC_MARKET); self._dir=0; self._entry_i=None
        ch_high=max(highs); ch_low=min(lows)
        vol=self._vol(closes)
        if vol is None or vol<=0: return Signal.HOLD
        scale=min(self.max_frac, self.target_daily_vol/(vol*math.sqrt(24.0)))
        want=0
        if px>ch_high: want=1
        elif px<ch_low: want=-1
        if want!=0 and want!=self._dir:
            if self._dir!=0: ctx.close_position(self.EXEC_MARKET)
            eq=ctx.account.equity
            if eq>0 and px>0:
                size=scale*eq/px
                if size>0:
                    side=Side.LONG if want>0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET,side,size)
                    self._dir=want; self._entry_i=i
        return Signal.HOLD
