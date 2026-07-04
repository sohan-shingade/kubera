import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

# proven ARB-structure return-sign vol-target TSMOM, parametrized by market
TPL = '''
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class ScreenTSMOM(Strategy):
    EXEC_MARKET = "{MKT}"
    def __init__(self, formation_h: int = {F}, vol_window_h: int = 336, rebalance_h: int = 8,
                 target_daily_vol: float = {TV}, max_frac: float = 1.0):
        self.formation_h=formation_h; self.vol_window_h=vol_window_h; self.rebalance_h=rebalance_h
        self.target_daily_vol=target_daily_vol; self.max_frac=max_frac
        self._cur_frac=0.0; self._i=0
    @property
    def name(self): return f"ScreenTSMOM({{self.EXEC_MARKET}},{{self.formation_h}}h)"
    def reset(self): self._cur_frac=0.0; self._i=0
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        i=self._i; self._i=i+1
        need=max(self.formation_h,self.vol_window_h)+1
        if i % self.rebalance_h!=0 or len(history)<need: return Signal.HOLD
        closes=[c.close for c in history[-need:]]+[candle.close]
        pn=closes[-1]; pf=closes[-1-self.formation_h]
        if pn<=0 or pf<=0: return Signal.HOLD
        mom=math.log(pn/pf)
        sub=closes[-(self.vol_window_h+1):]; rets=[]
        for a,b in zip(sub[:-1],sub[1:]):
            if a>0 and b>0: rets.append(math.log(b/a))
        if len(rets)<2: return Signal.HOLD
        m=sum(rets)/len(rets); vol=(sum((x-m)**2 for x in rets)/len(rets))**0.5
        if vol<=0: return Signal.HOLD
        sign=1.0 if mom>0 else (-1.0 if mom<0 else 0.0)
        raw=sign*self.target_daily_vol/(vol*math.sqrt(24.0))
        target=max(-self.max_frac,min(self.max_frac,raw))
        self._rebalance_to(target,candle.close,ctx); return Signal.HOLD
    def _rebalance_to(self,target,price,ctx):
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
        ctx.market_order(self.EXEC_MARKET, Side.LONG if delta>0 else Side.SHORT, size)
        self._cur_frac=target
'''
outdir=Path("firm/research/_scratch/_tsmomscreen")
# screen: fresh/allowed markets, formation 336, tv 0.009 (matches proven ARB)
for mkt in ["DOGE-PERP","WIF-PERP","JUP-PERP","PYTH-PERP","BONK-PERP"]:
    p=outdir/f"_s_{mkt}.py"; p.write_text(TPL.format(MKT=mkt,F=336,TV=0.009))
    cfg=dict(start_date="2023-11-01",end_date="2026-03-23",initial_capital=10_000.0,
             universe=f"{mkt} on Hyperliquid",store_path="data/flint.duckdb",
             raw_output_dir=str(outdir/"raw"),include_funding=True)
    try:
        r=run_backtest(p,cfg)
        print(f"{mkt:12s} net={r['oos_sharpe']:.3f} gross={r.get('oos_sharpe_gross',0):.3f} "
              f"trades={r['trades_count']} dd={r['max_drawdown_pct']:.1f} turn={r['turnover_annualized']:.1f} ret={r['total_return_pct']:.1f}")
    except Exception as e:
        print(f"{mkt:12s} ERR {repr(e)[:120]}")
