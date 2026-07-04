import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
tmpl=Path("firm/research/_scratch/_altfundts0630/strat_cont.py").read_text()
mkts=["ARB-PERP","SUI-PERP","LINK-PERP","AVAX-PERP","XRP-PERP","DOGE-PERP"]
windows={"full":("2023-11-01","2026-03-31"),"is":("2023-11-01","2025-01-15"),"oos":("2025-01-16","2026-03-31")}
out={}
for mk in mkts:
    src=re.sub(r'EXEC_MARKET = "[A-Z]+-PERP"', f'EXEC_MARKET = "{mk}"', tmpl)
    p=Path(f"firm/research/_scratch/_altfundts0630/_c_{mk.split('-')[0]}.py"); p.write_text(src)
    out[mk]={}
    for wn,(s,e) in windows.items():
        try:
            r=run_backtest(p,{"start_date":s,"end_date":e,"initial_capital":10000.0,
                "universe":f"{mk} on Hyperliquid","store_path":"data/flint.duckdb",
                "raw_output_dir":f"firm/research/_scratch/_altfundts0630/rawc_{mk.split('-')[0]}_{wn}",
                "include_funding":True,"funding_venue":"hyperliquid"})
            out[mk][wn]={"rf":round(r["oos_sharpe"],3),"g":round(r["oos_sharpe_gross"],3),
                "trd":r["trades_count"],"to":round(r["turnover_annualized"],1),"dd":round(r["max_drawdown_pct"],1)}
        except Exception as ex: out[mk][wn]={"err":str(ex)[:70]}
    print(mk,"FULLrf",out[mk]["full"].get("rf"),"IS",out[mk]["is"].get("rf"),"OOS",out[mk]["oos"].get("rf"),
          "| gIS",out[mk]["is"].get("g"),"gOOS",out[mk]["oos"].get("g"),"trd",out[mk]["full"].get("trd"),"to",out[mk]["full"].get("to"))
Path("firm/research/_scratch/_altfundts0630/scan_cont.json").write_text(json.dumps(out,indent=2))
