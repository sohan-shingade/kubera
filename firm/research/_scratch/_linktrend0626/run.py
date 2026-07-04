from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base=Path("firm/research/_scratch/_linktrend0626")
tmpl=(base/"strat.py").read_text()
def run(mkt,tv,start,end,tag):
    sp=base/f"s_{mkt.split('-')[0]}_{tag}.py"
    sp.write_text(tmpl.replace("__MKT__",mkt).replace("target_daily_vol:float=0.006",f"target_daily_vol:float={tv}"))
    cfg={"start_date":start,"end_date":end,"initial_capital":10_000.0,"universe":f"{mkt} on Hyperliquid",
         "store_path":"data/flint.duckdb","raw_output_dir":str(base/f"raw_{mkt.split('-')[0]}_{tag}"),"include_funding":True}
    r=run_backtest(sp,cfg)
    print(f"{mkt} tv{tv} {tag} {start[:7]}->{end[:7]}: oos={r.get('oos_sharpe'):.3f} gross={r.get('oos_sharpe_gross'):.3f} tr={r.get('trades_count')} dd={r.get('max_drawdown_pct'):.1f} turn={r.get('turnover_annualized'):.0f} corr={r.get('correlation_to_live_book')}")
    return r
# LINK full window at two vol targets (pre-reg grid: tv in {0.006,0.008})
for tv in [0.006,0.008]:
    run("LINK-PERP",tv,"2023-11-01","2026-03-28",f"full_tv{tv}")
