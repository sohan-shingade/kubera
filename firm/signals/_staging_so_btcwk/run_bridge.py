"""Sanity-check BTC weekly magnitude reversal via firm bridge."""
import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

CFG = {
    "start_date": "2023-11-15",
    "end_date":   "2026-01-15",
    "initial_capital": 10_000.0,
    "universe": "BTC-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/signals/_staging_so_btcwk/raw",
    "include_funding": False,
}

strat_path = Path("firm/signals/_staging_so_btcwk/strategy.py")
result = run_backtest(strat_path, CFG)
out_path = Path("firm/signals/_staging_so_btcwk/prelim_backtest.json")
out_path.write_text(json.dumps(result, indent=2, default=str))
print("oos_sharpe (rf-adj):", result["oos_sharpe"])
print("oos_sharpe_gross  :", result.get("oos_sharpe_gross"))
print("trades            :", result["trades_count"])
print("turnover_annualized:", result["turnover_annualized"])
print("max_dd_pct        :", result["max_drawdown_pct"])
print("total_return_pct  :", result["total_return_pct"])
print("oos_period        :", result["oos_period"])
