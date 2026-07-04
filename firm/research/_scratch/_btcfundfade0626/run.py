from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base=Path("firm/research/_scratch/_btcfundfade0626")
tmpl=(base/"strat.py").read_text()
def run(z,hold,start,end,tag,lev=0.9):
    sp=base/f"s_{tag}.py"
    src=tmpl.replace("z_thr: float = 1.5",f"z_thr: float = {z}").replace("hold_h: int = 24",f"hold_h: int = {hold}").replace("leverage: float = 0.9",f"leverage: float = {lev}")
    sp.write_text(src)
    cfg={"start_date":start,"end_date":end,"initial_capital":10_000.0,"universe":"BTC-PERP on Hyperliquid",
         "store_path":"data/flint.duckdb","raw_output_dir":str(base/f"raw_{tag}"),"include_funding":True}
    r=run_backtest(sp,cfg)
    print(f"BTC z{z} h{hold} lev{lev} {tag} {start[:7]}->{end[:7]}: oos={r.get('oos_sharpe'):.3f} gross={r.get('oos_sharpe_gross'):.3f} tr={r.get('trades_count')} dd={r.get('max_drawdown_pct'):.1f} turn={r.get('turnover_annualized'):.0f}")
    return r
# pre-reg grid: z in {1.0,1.5,2.0}, hold 24, full window
for z in [1.0,1.5,2.0]:
    run(z,24,"2023-11-01","2026-03-28",f"full_z{z}")
