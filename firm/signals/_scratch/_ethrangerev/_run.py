import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

cfg = {
    "start_date": "2023-11-01",
    "end_date":   "2026-03-21",
    "initial_capital": 10_000.0,
    "universe": "ETH-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/signals/_scratch/_ethrangerev/raw",
    "include_funding": True,
}
r = run_backtest(Path("firm/signals/_scratch/_ethrangerev/strategy.py"), cfg)
keys = ["oos_sharpe","is_sharpe","sharpe","trades_count","total_return",
        "max_drawdown","turnover_annualized","deployment_fraction"]
print("=== central N168/H24/0.15-0.85 ===")
for k in keys:
    if k in r: print(f"{k:24} {r[k]}")
Path("firm/signals/_scratch/_ethrangerev/prelim_backtest.json").write_text(json.dumps(r, indent=2, default=str))
