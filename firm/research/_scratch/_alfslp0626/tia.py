from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base = Path("firm/research/_scratch/_alfslp0626")
tmpl = (base / "strat_template.py").read_text()
def run(lev, start, end, tag):
    sp = base / f"strat_TIA_{tag}.py"
    sp.write_text(tmpl.replace("__MKT__","TIA-PERP").replace("leverage: float = 0.45", f"leverage: float = {lev}"))
    cfg={"start_date":start,"end_date":end,"initial_capital":10_000.0,
         "universe":"TIA-PERP on Hyperliquid","store_path":"data/flint.duckdb",
         "raw_output_dir":str(base/f"raw_TIA_{tag}"),"include_funding":True}
    r=run_backtest(sp,cfg)
    print(f"TIA lev{lev} {tag} {start}->{end}: oos={r.get('oos_sharpe'):.3f} gross={r.get('oos_sharpe_gross'):.3f} trades={r.get('trades_count')} dd={r.get('max_drawdown_pct'):.1f} turn={r.get('turnover_annualized'):.0f}")
    return r
# leverage scan on FULL window for dd/rail
for lev in [0.45,0.30,0.25]:
    run(lev,"2023-11-01","2026-03-28",f"full{int(lev*100)}")
# date-split honesty check at chosen 0.30
print("--- date split @0.30 ---")
run(0.30,"2023-11-01","2025-06-30","IS")
run(0.30,"2025-06-30","2026-03-28","OOS")
# reproducibility: re-run full @0.30
print("--- repro @0.30 ---")
run(0.30,"2023-11-01","2026-03-28","repro")
