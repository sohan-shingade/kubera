"""Reproducibility (fresh process each) + IS/OOS hand-split for BNB hi=0.55."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from orchestrator.flint_bridge import run_backtest

SCRATCH = Path(__file__).resolve().parent
STRAT = SCRATCH / "_v_BNB_0.55.py"  # winner, written by screen.py

WINDOWS = {
    "full": ("2023-11-01", "2026-03-15"),
    "is":   ("2023-11-01", "2025-03-01"),
    "oos":  ("2025-03-01", "2026-03-15"),
}


def run(window_key):
    s, e = WINDOWS[window_key]
    res = run_backtest(STRAT, {
        "start_date": s, "end_date": e,
        "initial_capital": 10_000.0,
        "universe": "BNB-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(SCRATCH / f"vraw_{window_key}_{sys.argv[2]}"),
        "include_funding": True,
    })
    return {k: res.get(k) for k in (
        "oos_sharpe", "oos_sharpe_gross", "trades_count",
        "max_drawdown_pct", "turnover_annualized", "total_return_pct")}


if __name__ == "__main__":
    # usage: verify.py <window> <tag>
    print(json.dumps(run(sys.argv[1])))
