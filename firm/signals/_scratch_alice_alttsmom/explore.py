import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

TEMPLATE = '''
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class AltVolTargetTSMOM(Strategy):
    EXEC_MARKET = "__MARKET__"
    def __init__(self, formation_h=336, vol_window_h=336, rebalance_h=24,
                 target_daily_vol=__TV__, max_frac=1.0):
        self.formation_h=formation_h; self.vol_window_h=vol_window_h
        self.rebalance_h=rebalance_h; self.target_daily_vol=target_daily_vol
        self.max_frac=max_frac; self._cur_frac=0.0; self._i=0
    @property
    def name(self):
        return f"AltVolTargetTSMOM({self.EXEC_MARKET},f{self.formation_h}h,tv{self.target_daily_vol:.3f})"
    def reset(self):
        self._cur_frac=0.0; self._i=0
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        i=self._i; self._i=i+1
        need=max(self.formation_h,self.vol_window_h)+1
        if i % self.rebalance_h != 0 or len(history) < need: return Signal.HOLD
        closes=[c.close for c in history[-need:]]+[candle.close]
        px_now=closes[-1]; px_form=closes[-1-self.formation_h]
        if px_now<=0 or px_form<=0: return Signal.HOLD
        mom=math.log(px_now/px_form)
        rets=[]; sub=closes[-(self.vol_window_h+1):]
        for a,b in zip(sub[:-1],sub[1:]):
            if a>0 and b>0: rets.append(math.log(b/a))
        if len(rets)<2: return Signal.HOLD
        m=sum(rets)/len(rets)
        vol=(sum((x-m)**2 for x in rets)/len(rets))**0.5
        if vol<=0: return Signal.HOLD
        sign=1.0 if mom>0 else (-1.0 if mom<0 else 0.0)
        raw=sign*self.target_daily_vol/(vol*math.sqrt(24.0))
        target=max(-self.max_frac,min(self.max_frac,raw))
        self._rebal(target,candle.close,ctx); return Signal.HOLD
    def _rebal(self,target,price,ctx):
        if price<=0: return
        cur=self._cur_frac; eq=ctx.account.equity
        if eq<=0: return
        if (cur>0 and target<=0) or (cur<0 and target>=0):
            if cur!=0: ctx.close_position(self.EXEC_MARKET)
            self._cur_frac=0.0; cur=0.0
        delta=target-cur
        if abs(delta)<1e-6: return
        size=abs(delta)*eq/price
        if size<=0: return
        side=Side.LONG if delta>0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET,side,size); self._cur_frac=target
'''

SCR = Path("firm/signals/_scratch_alice_alttsmom")
WINDOWS = {"full":("2023-11-01","2026-03-24"),"h1":("2023-11-01","2025-01-10"),"h2":("2025-01-10","2026-03-24")}

def run_one(market, tv, win):
    s,e = WINDOWS[win]
    p = SCR/f"_s_{market.split('-')[0]}_{int(tv*1000)}.py"
    p.write_text(TEMPLATE.replace("__MARKET__",market).replace("__TV__",str(tv)))
    cfg = dict(start_date=s, end_date=e, initial_capital=10000.0,
               universe=f"{market} on Hyperliquid", store_path="data/flint.duckdb",
               raw_output_dir=str(SCR/"raw"), include_funding=True)
    return run_backtest(p, cfg)

results={}
for market in ["ARB-PERP","OP-PERP","INJ-PERP"]:
    for tv in [0.007,0.009]:
        key=f"{market.split('-')[0]}_tv{tv}"
        try:
            full=run_one(market,tv,"full"); h1=run_one(market,tv,"h1"); h2=run_one(market,tv,"h2")
            results[key]=dict(full_net=round(full["oos_sharpe"],3),gross=round(full["oos_sharpe_gross"],3),
                dd=round(full["max_drawdown_pct"],1),turn=round(full["turnover_annualized"],1),
                tr=full["trades_count"],h1=round(h1["oos_sharpe"],3),h2=round(h2["oos_sharpe"],3))
            print(key,results[key])
        except Exception as ex:
            print(key,"ERR",repr(ex)[:140])
print("===RESULTS==="); print(json.dumps(results,indent=1))
