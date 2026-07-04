import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE=Path("firm/research/_scratch/_alavax")
SRC=(BASE/"strategy.py").read_text()
UNIV="AVAX-PERP on Hyperliquid"
def variant(f,tv):
    t=SRC; t=re.sub(r"formation_h: int = \d+",f"formation_h: int = {f}",t)
    t=re.sub(r"vol_window_h: int = \d+",f"vol_window_h: int = {f}",t)
    t=re.sub(r"target_daily_vol: float = [\d.]+",f"target_daily_vol: float = {tv}",t)
    p=BASE/f"_v_f{f}_tv{tv}.py"; p.write_text(t); return p
def cfg(s,e,raw): return {"start_date":s,"end_date":e,"initial_capital":10000.0,
    "universe":UNIV,"store_path":"data/flint.duckdb","raw_output_dir":str(BASE/raw),"include_funding":True}
VAR=[(168,0.009),(336,0.009),(504,0.009)]
for lbl,(s,e) in [("IS","2023-11-01/2025-05-31"),("OOS","2025-06-01/2026-03-24")]:
    s,e=(s.split("/")[0], s.split("/")[1]) if "/" in s else (s,e)
print("=== IS 2023-11-01->2025-05-31 ===")
for f,tv in VAR:
    p=variant(f,tv); r=run_backtest(p,cfg("2023-11-01","2025-05-31",f"raw_is_{f}")); 
    print(f"f{f}: net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}")
print("=== OOS 2025-06-01->2026-03-24 ===")
for f,tv in VAR:
    p=variant(f,tv); r=run_backtest(p,cfg("2025-06-01","2026-03-24",f"raw_oos_{f}"))
    print(f"f{f}: net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}")
