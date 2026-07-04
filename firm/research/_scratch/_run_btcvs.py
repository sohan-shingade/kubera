from pathlib import Path
from orchestrator.flint_bridge import run_backtest
import json, sys

L=int(sys.argv[1]); V=int(sys.argv[2]); vs=(sys.argv[3]=="1"); cap=float(sys.argv[4])
sp="firm/research/_scratch/btcvstsmom_strategy.py"
# patch defaults by writing a tiny subclass? simpler: edit via env not possible; use config-independent: bridge instantiates default class.
res=run_backtest(Path(sp),{
 "start_date":"2023-11-01","end_date":"2026-03-15","initial_capital":10000.0,
 "universe":"BTC-PERP on Hyperliquid","store_path":"data/flint.duckdb",
 "raw_output_dir":"firm/research/_scratch/raw","include_funding":False,
})
print(json.dumps({k:res.get(k) for k in("oos_sharpe","is_sharpe","sharpe","trades_count","total_return","turnover_annualized","max_drawdown","deployment_fraction")}, default=str))
