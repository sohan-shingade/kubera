from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base=Path("firm/research/_scratch/_altfundfade0626")
tmpl=(base/"strat.py").read_text()
def run(mkt,z,gate,start,end,tag,lev=0.5,hold=48):
    sp=base/f"s_{mkt.split('-')[0]}_{tag}.py"
    src=(tmpl.replace("__MKT__",mkt).replace("z_thr:float=1.5",f"z_thr:float={z}")
         .replace("gate:float=2.0",f"gate:float={gate}").replace("leverage:float=0.5",f"leverage:float={lev}")
         .replace("hold_h:int=48",f"hold_h:int={hold}"))
    sp.write_text(src)
    cfg={"start_date":start,"end_date":end,"initial_capital":10_000.0,"universe":f"{mkt} on Hyperliquid",
         "store_path":"data/flint.duckdb","raw_output_dir":str(base/f"raw_{mkt.split('-')[0]}_{tag}"),"include_funding":True}
    r=run_backtest(sp,cfg)
    print(f"{mkt} z{z} g{gate} lev{lev} {tag} {start[:7]}->{end[:7]}: oos={r.get('oos_sharpe'):.3f} gr={r.get('oos_sharpe_gross'):.3f} tr={r.get('trades_count')} dd={r.get('max_drawdown_pct'):.1f} turn={r.get('turnover_annualized'):.0f}")
    return r
# TIA and WIF, ungated (g0) vs gated (g2.0), z1.5 hold48, full window
for mkt in ["TIA-PERP","WIF-PERP"]:
    run(mkt,1.5,0.0,"2023-11-01","2026-03-28","full_ungated")
    run(mkt,1.5,2.0,"2023-11-01","2026-03-28","full_gated")
