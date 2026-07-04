"""IS probe of orthogonal mechanisms to find a bridge-positive, non-momentum edge.
Writes a throwaway strategy file per idea, runs the real bridge on the IS window."""
import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

D = Path("firm/research/_scratch/_btcfundfade0626")
IS = dict(start_date="2023-11-01", end_date="2025-03-28", initial_capital=10_000.0,
          store_path="data/flint.duckdb", raw_output_dir=str(D / "raw_probe"))

# --- idea A: Donchian channel breakout (trend structure), single market ---
DONCHIAN = '''
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side
class DonchianBreak(Strategy):
    def __init__(self, entry:int=168, exit:int=48, size:float=0.95, market:str="MKT"):
        self.entry=entry; self.exit=exit; self.size=size; self.market=market
    @property
    def name(self): return f"DonchianBreak({self.entry}/{self.exit})"
    def reset(self): pass
    def _side(self,ctx):
        for p in ctx.positions:
            if p.size!=0: return p.side
        return None
    def on_candle(self, candle, history, ctx=None):
        if ctx is None or len(history)<self.entry+1: return Signal.HOLD
        h=history[:-1]
        hi=max(c.high for c in h[-self.entry:]); lo=min(c.low for c in h[-self.entry:])
        xh=max(c.high for c in h[-self.exit:]); xl=min(c.low for c in h[-self.exit:])
        cur=self._side(ctx); px=candle.close
        target=cur
        if px>hi: target=Side.LONG
        elif px<lo: target=Side.SHORT
        elif cur==Side.LONG and px<xl: target=None
        elif cur==Side.SHORT and px>xh: target=None
        if target==cur: return Signal.HOLD
        if cur is not None: ctx.close_position(self.market)
        if target is not None:
            sz=(ctx.account.equity*self.size)/px
            if sz>0: ctx.market_order(self.market,target,sz)
        return Signal.HOLD
'''

# --- idea B: funding-FOLLOW sign check (continuation), BTC ---
FOLLOW = D.joinpath("strategy.py").read_text()  # reuse fade, then flip sign

def run(src, mkt, universe, funding=False, **patch):
    p = D / "_probe_strat.py"
    s = src.replace('market:str="MKT"', f'market:str="{mkt}"')
    for k,v in patch.items(): s=re.sub(rf'self\.{k}=\w+', f'self.{k}={v}', s)
    p.write_text(s)
    cfg=dict(IS, universe=universe, include_funding=funding)
    r=run_backtest(p,cfg)
    return r

for mkt in ["LINK-PERP","OP-PERP","BNB-PERP"]:
    uni=f"{mkt} on Hyperliquid"
    r=run(DONCHIAN, mkt, uni)
    print(f"Donchian {mkt:10s} IS rf-adj={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} "
          f"trades={r['trades_count']} turn={r['turnover_annualized']:.1f} dd={r['max_drawdown_pct']:.1f}")

# funding-follow: flip the fade by swapping SHORT<->LONG in the fade source
flip = FOLLOW.replace("target = Side.SHORT", "target = Side.__LONG__").replace("target = Side.LONG", "target = Side.SHORT").replace("Side.__LONG__","Side.LONG")
p=D/"_probe_follow.py"; p.write_text(flip)
r=run_backtest(p, dict(IS, universe="BTC-PERP, ETH-PERP on Hyperliquid", include_funding=True))
print(f"FundingFOLLOW BTC IS rf-adj={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.1f}")
