import json, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

def run(start, end, tag):
    cfg = {
        "start_date": start,
        "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "BNB-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": "firm/signals/_scratch/_bnbwkrev/raw",
        "include_funding": True,
    }
    r = run_backtest(Path("firm/signals/_scratch/_bnbwkrev/strategy.py"), cfg)
    keys = ["oos_sharpe","oos_sharpe_gross","trades_count","turnover_annualized",
            "max_drawdown_pct","total_return_pct","walk_forward_sharpe"]
    print(f"=== {tag} {start}..{end} ===")
    for k in keys:
        if k in r: print(f"  {k:22} {r[k]}")
    return r

# Full window (headline OOS), IS half, true post-IS holdout
full = run("2023-11-01","2026-03-15","FULL")
run("2023-11-01","2025-03-15","IS")
run("2025-03-15","2026-03-15","HOLDOUT")
Path("firm/signals/_scratch/_bnbwkrev/prelim_backtest.json").write_text(json.dumps(full, indent=2, default=str))
