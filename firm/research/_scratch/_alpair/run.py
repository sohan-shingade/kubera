import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE = Path("firm/research/_scratch/_alpair")
SRC = (BASE/"strategy.py").read_text()
UNIV = "ARB-PERP, OP-PERP on Hyperliquid"
def variant(N, ze):
    t = SRC
    t = re.sub(r"lookback_days: int = \d+", f"lookback_days: int = {N}", t)
    t = re.sub(r"entry_z: float = [\d.]+", f"entry_z: float = {ze}", t)
    p = BASE/f"_v_N{N}_z{ze}.py"; p.write_text(t); return p
def cfg(start,end,raw): return {"start_date":start,"end_date":end,"initial_capital":10000.0,
    "universe":UNIV,"store_path":"data/flint.duckdb","raw_output_dir":str(BASE/raw),"include_funding":False}
VAR=[(30,1.5),(30,2.0),(60,1.5),(60,2.0)]
print("=== IS 2023-11-01 -> 2025-05-31 ===")
isr={}
for N,ze in VAR:
    p=variant(N,ze); r=run_backtest(p,cfg("2023-11-01","2025-05-31",f"raw_is_{N}_{ze}")); isr[(N,ze)]=r
    print(f"N{N} z{ze}: net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}")
