import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
tmpl=Path("firm/research/_scratch/_altfundts0630/strat_tmpl.py").read_text()
windows={"full":("2023-11-01","2026-03-31"),"is":("2023-11-01","2025-01-15"),"oos":("2025-01-16","2026-03-31")}
# ARB event version, vary ONLY target_frac (sizing/risk target). Same signal, same z=1.5, hold=24.
for mk in ["ARB-PERP","SUI-PERP"]:
  for tf in [0.30,0.50,0.75,1.0]:
    src=re.sub(r'EXEC_MARKET = "[A-Z]+-PERP"', f'EXEC_MARKET = "{mk}"', tmpl)
    src=re.sub(r'target_frac=0.30', f'target_frac={tf}', src)
    p=Path(f"firm/research/_scratch/_altfundts0630/_z_{mk.split('-')[0]}_{int(tf*100)}.py"); p.write_text(src)
    res={}
    for wn,(s,e) in windows.items():
        r=run_backtest(p,{"start_date":s,"end_date":e,"initial_capital":10000.0,
            "universe":f"{mk} on Hyperliquid","store_path":"data/flint.duckdb",
            "raw_output_dir":f"firm/research/_scratch/_altfundts0630/rawz_{mk.split('-')[0]}_{int(tf*100)}_{wn}",
            "include_funding":True,"funding_venue":"hyperliquid"})
        res[wn]=(round(r["oos_sharpe"],3),round(r["oos_sharpe_gross"],3),r["trades_count"],round(r["turnover_annualized"],1),round(r["max_drawdown_pct"],1))
    print(f"{mk} tf={tf}: FULLrf {res['full'][0]} (g{res['full'][1]}) IS {res['is'][0]} OOS {res['oos'][0]} | trd {res['full'][2]} to {res['full'][3]} dd {res['full'][4]}")
