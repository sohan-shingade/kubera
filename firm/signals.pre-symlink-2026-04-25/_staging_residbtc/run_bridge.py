"""Run the staged strategy through the firm bridge to produce prelim_backtest.json."""
import json
from pathlib import Path

from orchestrator.flint_bridge import run_backtest

STAGING = Path("firm/signals/_staging_residbtc")
strategy_path = STAGING / "strategy.py"

config = {
    "start_date": "2024-01-01",
    "end_date":   "2026-01-21",   # >= 90d before today (2026-04-25)
    "initial_capital": 10_000.0,
    "universe": "SOL-PERP, BTC-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "raw_output_dir": str(STAGING / "raw"),
    "include_funding": False,   # strategy doesn't use funding rates
}

result = run_backtest(strategy_path, config)
out = STAGING / "prelim_backtest.json"
out.write_text(json.dumps(result, indent=2, default=str))
print("oos_sharpe:", result["oos_sharpe"])
print("oos_sharpe_gross:", result["oos_sharpe_gross"])
print("trades_count:", result["trades_count"])
print("turnover_annualized:", result["turnover_annualized"])
print("max_drawdown_pct:", result["max_drawdown_pct"])
print("total_return_pct:", result["total_return_pct"])
print("oos_period:", result["oos_period"])
