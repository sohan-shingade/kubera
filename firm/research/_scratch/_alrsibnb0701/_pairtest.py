import sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
tmpl=Path("firm/signals/sig_injrndrv0701/strategy.py").read_text()
def make(primary,hedge,cls):
    c=tmpl.replace('PRIMARY = "INJ-PERP"','PRIMARY = "%s-PERP"'%primary)
    c=c.replace('HEDGE = "RENDER-PERP"','HEDGE = "%s-PERP"'%hedge)
    c=c.replace('class InjRenderSpreadReversion','class %s'%cls)
    c=c.replace('InjRenderSpreadReversion(','%s('%cls)
    return c
def cfg(primary,hedge,a,b): return {"start_date":a,"end_date":b,"initial_capital":10000.0,
    "universe":"%s-PERP, %s-PERP on Hyperliquid"%(primary,hedge),"store_path":"data/flint.duckdb",
    "raw_output_dir":"firm/research/_scratch/_alrsibnb0701/raw","include_funding":True}
primary,hedge=sys.argv[1],sys.argv[2]
p=Path("firm/research/_scratch/_alrsibnb0701/_pt.py");p.write_text(make(primary,hedge,"PairRV"))
for tag,a,b in [("FULL","2023-11-01","2026-04-01"),("H1","2023-11-01","2025-01-01"),("H2","2025-01-01","2026-04-01")]:
    r=run_backtest(p,cfg(primary,hedge,a,b))
    print("%s %s/%s"%(tag,primary,hedge),{k:round(r[k],3) if isinstance(r[k],float) else r[k] for k in ["oos_sharpe","oos_sharpe_gross","trades_count","turnover_annualized","max_drawdown_pct"]})
