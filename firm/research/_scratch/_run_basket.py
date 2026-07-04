from pathlib import Path
from orchestrator.flint_bridge import run_backtest
import json
sp="firm/research/_scratch/basketvstsmom_strategy.py"
res=run_backtest(Path(sp),{
 "start_date":"2023-11-01","end_date":"2026-03-15","initial_capital":10000.0,
 "universe":"BTC-PERP, ETH-PERP, SOL-PERP on Hyperliquid","store_path":"data/flint.duckdb",
 "raw_output_dir":"firm/research/_scratch/raw_b","include_funding":False,
})
print(json.dumps({k:res.get(k) for k in("oos_sharpe","is_sharpe","sharpe","trades_count","total_return","turnover_annualized","max_drawdown","deployment_fraction")}, default=str))
