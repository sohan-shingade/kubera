"""IS-only window for BTC weekly fade."""
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

CFG = {
    "start_date": "2024-01-01",
    "end_date":   "2024-12-31",
    "initial_capital": 10_000.0,
    "universe": "BTC-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/signals/_staging_so_btcwk/raw_is",
    "include_funding": False,
}

strat_path = Path("firm/signals/_staging_so_btcwk/strategy.py")
result = run_backtest(strat_path, CFG)
print("IS oos_sharpe (rf-adj):", result["oos_sharpe"])
print("IS gross sharpe       :", result.get("oos_sharpe_gross"))
print("IS trades             :", result["trades_count"])
print("IS turnover           :", result["turnover_annualized"])
print("IS total return %     :", result["total_return_pct"])
