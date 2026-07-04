import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE=Path("firm/research/_scratch/_alpair")
SRC=(BASE/"strat_cont.py").read_text()
UNIV="ARB-PERP, OP-PERP on Hyperliquid"
def variant(N,zs):
    t=SRC; t=re.sub(r"lookback_days: int = \d+",f"lookback_days: int = {N}",t)
    t=re.sub(r"z_scale: float = [\d.]+",f"z_scale: float = {zs}",t)
    p=BASE/f"_c_N{N}_zs{zs}.py"; p.write_text(t); return p
def cfg(s,e,raw): return {"start_date":s,"end_date":e,"initial_capital":10000.0,
    "universe":UNIV,"store_path":"data/flint.duckdb","raw_output_dir":str(BASE/raw),"include_funding":False}
VAR=[(30,2.0),(30,3.0),(60,2.0),(60,3.0)]
print("=== IS 2023-11-01->2025-05-31 ===")
isr={}
for N,zs in VAR:
    p=variant(N,zs); r=run_backtest(p,cfg("2023-11-01","2025-05-31",f"raw_cis_{N}_{zs}")); isr[(N,zs)]=r
    print(f"N{N} zs{zs}: net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}")
best=max(isr,key=lambda k:isr[k]['oos_sharpe']); print("BEST IS:",best)
