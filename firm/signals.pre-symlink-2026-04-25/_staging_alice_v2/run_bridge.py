"""Sanity-check the strategy via orchestrator.flint_bridge.run_backtest.
Run IS, then OOS. Save OOS as prelim_backtest.json.
"""
from __future__ import annotations

import json
from pathlib import Path

from orchestrator.flint_bridge import run_backtest

BASE = Path(__file__).parent
STRAT = BASE / "strategy.py"

UNIVERSE = "SOL-PERP, BTC-PERP on Hyperliquid"
STORE = "data/flint.duckdb"


def run(label: str, start: str, end: str) -> dict:
    cfg = {
        "start_date": start,
        "end_date": end,
        "initial_capital": 10_000.0,
        "universe": UNIVERSE,
        "store_path": STORE,
        "raw_output_dir": str(BASE / f"raw_{label}"),
        "include_funding": False,  # this strategy does not consume funding
    }
    result = run_backtest(STRAT, cfg)
    print(
        f"[{label}] Sharpe(rf-adj)={result['oos_sharpe']:+.3f} "
        f"gross_IR={result['oos_sharpe_gross']:+.3f} "
        f"trades={result['trades_count']} "
        f"turnover={result['turnover_annualized']:.1f}x "
        f"ret={result['total_return_pct']:+.2f}% "
        f"DD={result['max_drawdown_pct']:+.2f}% "
        f"period={result['oos_period']}"
    )
    return result


if __name__ == "__main__":
    is_res = run("IS", "2023-11-01", "2025-01-15")
    oos_res = run("OOS", "2025-01-15", "2026-01-15")
    out = BASE / "prelim_backtest.json"
    out.write_text(json.dumps(oos_res, indent=2, default=str))
    print(f"\nSaved OOS result to {out}")
