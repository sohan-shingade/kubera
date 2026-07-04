import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE=Path("firm/research/_scratch/_solclv0623/strat_gated.py"); SRC=BASE.read_text()
TMP=Path("firm/research/_scratch/_solclv0623/_gv.py"); RAW="firm/research/_scratch/_solclv0623/raw"
WINDOWS={"full":("2023-11-01","2026-03-15"),"is":("2023-11-01","2025-08-31"),"oos":("2025-09-01","2026-03-15")}
VARIANTS=[("ETH-PERP",168),("ETH-PERP",336),("BNB-PERP",168),("BNB-PERP",336)]
def make(sma): TMP.write_text(re.sub(r"sma_h: int = \d+", f"sma_h: int = {sma}", SRC))
def run_one(mkt,win):
    s,e=WINDOWS[win]
    r=run_backtest(TMP,dict(start_date=s,end_date=e,initial_capital=10_000.0,
        universe=f"{mkt} on Hyperliquid",store_path="data/flint.duckdb",
        raw_output_dir=RAW,include_funding=True))
    return dict(net=round(r["oos_sharpe"],3),gross=round(r["oos_sharpe_gross"],3),
        trades=r["trades_count"],turn=round(r["turnover_annualized"],1),
        dd=round(r["max_drawdown_pct"],1),ret=round(r["total_return_pct"],1))
out=[]
for mkt,sma in VARIANTS:
    make(sma); row={"mkt":mkt,"sma":sma}
    for w in ("full","is","oos"):
        try: row[w]=run_one(mkt,w)
        except Exception as ex: row[w]={"err":str(ex)[:140]}
    out.append(row); print(json.dumps(row))
Path("firm/research/_scratch/_solclv0623/gated_result.json").write_text(json.dumps(out,indent=2)); print("DONE")
