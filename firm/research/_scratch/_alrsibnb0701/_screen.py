import json,time
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base=Path("firm/research/_scratch/_alrsibnb0701/strategy.py").read_text()
IS={"start_date":"2023-11-01","end_date":"2025-04-01","initial_capital":10000.0,
    "store_path":"data/flint.duckdb",
    "raw_output_dir":"firm/research/_scratch/_alrsibnb0701/raw","include_funding":True}
# eligible: exclude last-3 markets AVAX/XRP/DOGE; exclude dup-broken BTC/ETH; SOL too short
mkts=["INJ","SEI","TIA","SUI","OP","LINK","ARB","BNB","WIF","JUP","RENDER","BONK","PYTH"]
out=[]
for mk in mkts:
    code=base.replace('mkt = candle.market','mkt = candle.market')  # noop
    p=Path("firm/research/_scratch/_alrsibnb0701/_scr.py");p.write_text(base)
    cfg=dict(IS);cfg["universe"]="%s-PERP on Hyperliquid"%mk
    t=time.time()
    try:
        r=run_backtest(p,cfg)
        rec={"mkt":mk,"gross":round(r["oos_sharpe_gross"],3),"net":round(r["oos_sharpe"],3),
             "trades":r["trades_count"],"turn":round(r["turnover_annualized"],0),"dd":round(r["max_drawdown_pct"],1),"s":round(time.time()-t,0)}
    except Exception as e:
        rec={"mkt":mk,"err":str(e)[:80]}
    out.append(rec);print(json.dumps(rec),flush=True)
    Path("firm/research/_scratch/_alrsibnb0701/screen.json").write_text(json.dumps(out,indent=2))
