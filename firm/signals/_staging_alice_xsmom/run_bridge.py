"""Run the bridge for XSectMomentumBES — IS+OOS+full."""
from __future__ import annotations

import json
from pathlib import Path

from orchestrator.flint_bridge import run_backtest

STAGE = Path(__file__).resolve().parent
STRAT = STAGE / "strategy.py"

IS_START, IS_END = "2023-11-01", "2025-09-30"
OOS_START, OOS_END = "2025-10-01", "2026-01-15"
FULL_START, FULL_END = IS_START, OOS_END

COMMON = {
    "initial_capital": 10_000.0,
    "universe": "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "include_funding": False,
}

def run(tag: str, start: str, end: str) -> dict:
    cfg = dict(COMMON)
    cfg["start_date"] = start
    cfg["end_date"] = end
    cfg["raw_output_dir"] = str(STAGE / f"raw_{tag}")
    res = run_backtest(STRAT, cfg)
    print(f"[{tag}] {start}..{end}  oos_sharpe={res['oos_sharpe']:.4f}  "
          f"gross_ir={res['oos_sharpe_gross']:.4f}  trades={res['trades_count']}  "
          f"turnover={res['turnover_annualized']:.2f}  "
          f"ret%={res['total_return_pct']:.2f}  dd%={res['max_drawdown_pct']:.2f}")
    return res

if __name__ == "__main__":
    is_res = run("is", IS_START, IS_END)
    oos_res = run("oos", OOS_START, OOS_END)
    full_res = run("full", FULL_START, FULL_END)
    (STAGE / "prelim_backtest.json").write_text(json.dumps(oos_res, indent=2, default=str))
    (STAGE / "is_backtest.json").write_text(json.dumps(is_res, indent=2, default=str))
    (STAGE / "full_backtest.json").write_text(json.dumps(full_res, indent=2, default=str))
    print("wrote prelim_backtest.json (= OOS run)")
