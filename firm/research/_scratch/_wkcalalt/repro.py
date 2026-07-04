import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
cfg = {"start_date":"2023-11-01","end_date":"2026-03-15","initial_capital":10_000.0,
"universe":"TIA-PERP on Hyperliquid","store_path":"data/flint.duckdb",
"raw_output_dir":"firm/signals/_staging/raw","include_funding":True}
r = run_backtest(Path("firm/signals/_staging/strategy.py"), cfg)
print(json.dumps({k:r.get(k) for k in ["oos_sharpe","oos_sharpe_gross","walk_forward_sharpe","trades_count","turnover_annualized","max_drawdown_pct","total_return_pct","risk_free_rate_annual","transaction_costs_bps","oos_period"]}, default=str))
Path("firm/signals/_staging/prelim_backtest.json").write_text(json.dumps(r, indent=2, default=str))
