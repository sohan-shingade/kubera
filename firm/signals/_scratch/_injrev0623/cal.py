"""Weekly day-of-week calendar L/S screen across fresh markets via the bridge."""
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

TMPL = '''
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

class WeekCal(Strategy):
    EXEC_MARKET = "{MKT}"
    LONG_DAYS = {LONG}   # UTC weekday: Mon=0..Sun=6
    SHORT_DAYS = {SHORT}
    def __init__(self): self._cur=0.0
    @property
    def name(self): return "WeekCal({MKT},L{LONG}S{SHORT})"
    def reset(self): self._cur=0.0
    def on_candle(self, candle, history, ctx=None):
        if ctx is None: return Signal.HOLD
        wd = (candle.ts // 86400 + 3) % 7  # UTC weekday Mon=0 (epoch=Thu)
        tgt = 1.0 if wd in self.LONG_DAYS else (-1.0 if wd in self.SHORT_DAYS else 0.0)
        if tgt==self._cur: return Signal.HOLD
        cur=self._cur
        if (cur>0 and tgt<=0) or (cur<0 and tgt>=0):
            if cur!=0: ctx.close_position(self.EXEC_MARKET)
            cur=0.0; self._cur=0.0
        delta=tgt-cur
        if abs(delta)<1e-9: return Signal.HOLD
        eq=ctx.account.equity; px=candle.close
        if eq<=0 or px<=0: return Signal.HOLD
        size=abs(delta)*eq/px
        ctx.market_order(self.EXEC_MARKET, Side.LONG if delta>0 else Side.SHORT, size)
        self._cur=tgt
        return Signal.HOLD
'''

def bt(p, mkt, start, end):
    return run_backtest(p, {"start_date":start,"end_date":end,"initial_capital":10_000.0,
        "universe":f"{mkt} on Hyperliquid","store_path":"data/flint.duckdb",
        "raw_output_dir":"firm/signals/_scratch/_injrev0623/raw","include_funding":True})

LONG=(4,5); SHORT=(3,6)
mkts=["XRP-PERP","AVAX-PERP","OP-PERP","INJ-PERP","SUI-PERP","TIA-PERP","WIF-PERP","RENDER-PERP"]
print(f"=== Weekly L{LONG} S{SHORT}  FULL 23-11->26-03 ===")
res=[]
for m in mkts:
    p=Path(f"firm/signals/_scratch/_injrev0623/_cal_{m}.py")
    p.write_text(TMPL.format(MKT=m,LONG=LONG,SHORT=SHORT))
    try:
        r=bt(p,m,"2023-11-01","2026-03-15")
        print(f"{m:11s} sharpe={r['oos_sharpe']:+.3f} gross={r['oos_sharpe_gross']:+.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} ret%={r['total_return_pct']:+.1f}")
        res.append((m,p,r))
    except Exception as e:
        print(f"{m}: ERR {e}")
if res:
    m,p,_=max(res,key=lambda x:x[2]['oos_sharpe'])
    print(f"\n=== HOLDOUT best {m} ===")
    for lbl,s,e in [("IS 23-11>25-03","2023-11-01","2025-03-01"),("OOS 25-03>26-03","2025-03-01","2026-03-15")]:
        try:
            r=bt(p,m,s,e); print(f"{lbl}: sharpe={r['oos_sharpe']:+.3f} trades={r['trades_count']} ret%={r['total_return_pct']:+.1f}")
        except Exception as ex: print(f"{lbl}: ERR {ex}")
