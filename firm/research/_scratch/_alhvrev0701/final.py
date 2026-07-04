from pathlib import Path
from orchestrator.flint_bridge import run_backtest
import json
STRAT=Path("firm/research/_scratch/_alhvrev0701/strat_probe.py")
def cfg(s,e):
    return {"start_date":s,"end_date":e,"initial_capital":10000.0,
            "universe":"TIA-PERP on Hyperliquid","store_path":"data/flint.duckdb",
            "raw_output_dir":"firm/research/_scratch/_alhvrev0701/raw","include_funding":False}
r=run_backtest(STRAT,cfg("2023-11-01","2026-04-01"))
print("FINAL gated:", {k:round(r[k],3) if isinstance(r[k],float) else r[k] for k in
      ["oos_sharpe","oos_sharpe_gross","max_drawdown_pct","turnover_annualized","total_return_pct","trades_count"]})
json.dump(r,open("firm/research/_scratch/_alhvrev0701/final_result.json","w"),indent=1,default=str)

# ungated load-bearing check: regime_pctile=0 -> gate always open
strat_txt=STRAT.read_text().replace("regime_pctile: float = 70.0","regime_pctile: float = 0.0")
ung=Path("firm/research/_scratch/_alhvrev0701/strat_ungated.py"); ung.write_text(strat_txt)
ru=run_backtest(ung,cfg("2023-11-01","2026-04-01"))
print("UNGATED     :", {k:round(ru[k],3) if isinstance(ru[k],float) else ru[k] for k in
      ["oos_sharpe","oos_sharpe_gross","trades_count"]})
