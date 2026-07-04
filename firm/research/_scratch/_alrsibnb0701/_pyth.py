import json,itertools,time
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base=Path("firm/research/_scratch/_alrsibnb0701/strategy.py").read_text().replace("BNB-PERP","PYTH-PERP").replace("BnbRsiReversion","PythRsiReversion")
def cfg(a,b):
    return {"start_date":a,"end_date":b,"initial_capital":10000.0,"universe":"PYTH-PERP on Hyperliquid",
            "store_path":"data/flint.duckdb","raw_output_dir":"firm/research/_scratch/_alrsibnb0701/raw","include_funding":True}
def variant(period,os_,ob):
    c=base.replace("period: int = 14","period: int = %d"%period)
    c=c.replace("oversold: float = 30.0","oversold: float = %.1f"%os_)
    c=c.replace("overbought: float = 70.0","overbought: float = %.1f"%ob)
    return c
def run(code,a,b):
    p=Path("firm/research/_scratch/_alrsibnb0701/_pv.py");p.write_text(code)
    r=run_backtest(p,cfg(a,b))
    return {"oos":round(r["oos_sharpe"],3),"gross":round(r["oos_sharpe_gross"],3),"trd":r["trades_count"],"turn":round(r["turnover_annualized"],0),"dd":round(r["max_drawdown_pct"],1)}
grid=list(itertools.product([14,24],[(30,70),(25,75),(20,80)]))
IS=[]
for period,(o,b) in grid:
    code=variant(period,o,b)
    res=run(code,"2023-11-01","2025-04-01")
    res.update(period=period,band="%d/%d"%(o,b))
    IS.append(res);print("IS",json.dumps(res),flush=True)
    Path("firm/research/_scratch/_alrsibnb0701/pyth_is.json").write_text(json.dumps(IS,indent=1))
# pick best IS oos with trades>=80 and dd>-70
elig=[r for r in IS if r["trd"]>=80 and r["dd"]>-70]
best=max(elig or IS,key=lambda r:r["oos"])
print("BEST",json.dumps(best),flush=True)
code=variant(best["period"],*[int(x) for x in best["band"].split("/")])
full=run(code,"2023-11-01","2026-04-01")
h1=run(code,"2023-11-01","2025-01-01")
h2=run(code,"2025-01-01","2026-04-01")
out={"best":best,"full":full,"H1":h1,"H2":h2}
print("FINAL",json.dumps(out,indent=1),flush=True)
Path("firm/research/_scratch/_alrsibnb0701/pyth_final.json").write_text(json.dumps(out,indent=1))
