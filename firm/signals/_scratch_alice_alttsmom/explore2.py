import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

TEMPLATE = '''
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class AltVolScaledDonchian(Strategy):
    EXEC_MARKET = "__MARKET__"
    def __init__(self, channel_h=168, hold_h=48, vol_window_h=168,
                 target_daily_vol=__TV__, max_frac=1.0):
        self.channel_h=channel_h; self.hold_h=hold_h; self.vol_window_h=vol_window_h
        self.target_daily_vol=target_daily_vol; self.max_frac=max_frac
        self._cur_frac=0.0; self._i=0; self._entry_i=None; self._dir=0
    @property
    def name(self):
        return f"AltVolScaledDonchian({self.EXEC_MARKET},c{self.channel_h}h,h{self.hold_h}h,tv{self.target_daily_vol:.3f})"
    def reset(self):
        self._cur_frac=0.0; self._i=0; self._entry_i=None; self._dir=0
    def _vol(self,closes):
        rets=[]; sub=closes[-(self.vol_window_h+1):]
        for a,b in zip(sub[:-1],sub[1:]):
            if a>0 and b>0: rets.append(math.log(b/a))
        if len(rets)<2: return None
        m=sum(rets)/len(rets)
        return (sum((x-m)**2 for x in rets)/len(rets))**0.5
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        i=self._i; self._i=i+1
        need=max(self.channel_h,self.vol_window_h)+1
        if len(history) < need: return Signal.HOLD
        closes=[c.close for c in history[-need:]]+[candle.close]
        highs=[c.high for c in history[-self.channel_h:]]
        lows=[c.low for c in history[-self.channel_h:]]
        px=candle.close
        # timed exit
        if self._dir!=0 and self._entry_i is not None and (i-self._entry_i)>=self.hold_h:
            ctx.close_position(self.EXEC_MARKET); self._cur_frac=0.0; self._dir=0; self._entry_i=None
        ch_high=max(highs); ch_low=min(lows)
        vol=self._vol(closes)
        if vol is None or vol<=0: return Signal.HOLD
        scale=min(self.max_frac, self.target_daily_vol/(vol*math.sqrt(24.0)))
        want=0
        if px>ch_high: want=1
        elif px<ch_low: want=-1
        if want!=0 and want!=self._dir:
            if self._dir!=0: ctx.close_position(self.EXEC_MARKET); self._cur_frac=0.0
            eq=ctx.account.equity
            if eq>0 and px>0:
                size=scale*eq/px
                if size>0:
                    side=Side.LONG if want>0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET,side,size)
                    self._cur_frac=scale*want; self._dir=want; self._entry_i=i
        return Signal.HOLD
'''
SCR=Path("firm/signals/_scratch_alice_alttsmom")
WINDOWS={"full":("2023-11-01","2026-03-24"),"h1":("2023-11-01","2025-01-10"),"h2":("2025-01-10","2026-03-24")}
def run_one(market,tv,win):
    s,e=WINDOWS[win]
    p=SCR/f"_d_{market.split('-')[0]}_{int(tv*1000)}.py"
    p.write_text(TEMPLATE.replace("__MARKET__",market).replace("__TV__",str(tv)))
    cfg=dict(start_date=s,end_date=e,initial_capital=10000.0,
        universe=f"{market} on Hyperliquid",store_path="data/flint.duckdb",
        raw_output_dir=str(SCR/"raw"),include_funding=True)
    return run_backtest(p,cfg)
res={}
for market in ["ARB-PERP","OP-PERP","INJ-PERP"]:
    for tv in [0.008,0.012]:
        k=f"{market.split('-')[0]}_tv{tv}"
        try:
            f=run_one(market,tv,"full");h1=run_one(market,tv,"h1");h2=run_one(market,tv,"h2")
            res[k]=dict(net=round(f["oos_sharpe"],3),gross=round(f["oos_sharpe_gross"],3),
                dd=round(f["max_drawdown_pct"],1),turn=round(f["turnover_annualized"],1),
                tr=f["trades_count"],h1=round(h1["oos_sharpe"],3),h2=round(h2["oos_sharpe"],3))
            print(k,res[k])
        except Exception as ex: print(k,"ERR",repr(ex)[:140])
print("===",json.dumps(res))
