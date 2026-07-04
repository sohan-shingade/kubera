from pathlib import Path
from orchestrator.flint_bridge import run_backtest

STRAT = Path("firm/research/_scratch/_alhvrev0701/strat_probe.py")
MARKETS = ["OP-PERP","SUI-PERP","TIA-PERP","ARB-PERP"]
WINDOWS = {
  "full": ("2023-11-01","2026-04-01"),
  "h1":   ("2023-11-01","2025-01-15"),
  "h2":   ("2025-01-15","2026-04-01"),
}
def cfg(mkt,s,e):
    return {"start_date":s,"end_date":e,"initial_capital":10000.0,
            "universe":f"{mkt} on Hyperliquid","store_path":"data/flint.duckdb",
            "raw_output_dir":"firm/research/_scratch/_alhvrev0701/raw","include_funding":False}
for m in MARKETS:
    row={}
    for w,(s,e) in WINDOWS.items():
        try:
            r=run_backtest(STRAT,cfg(m,s,e))
            row[w]=(round(r["oos_sharpe"],3),round(r["oos_sharpe_gross"],3),r["trades_count"])
        except Exception as ex:
            row[w]=("ERR",str(ex)[:60],0)
    print(f"{m:10} full={row['full']}  h1={row['h1']}  h2={row['h2']}")
