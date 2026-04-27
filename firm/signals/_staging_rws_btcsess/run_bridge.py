"""Run the strategy through orchestrator.flint_bridge for IS and OOS slices."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path("/Users/sohan/Documents/kubera_dev/kubera-dashboard")
# Pin the dashboard (3.9-compatible) repo BEFORE the symlink-resolved kubera/.
sys.path.insert(0, str(REPO))

from orchestrator.flint_bridge import run_backtest  # noqa: E402

STAGING = REPO / "firm" / "signals" / "_staging_rws_btcsess"
STRATEGY = STAGING / "strategy.py"


def run_window(label: str, start: str, end: str) -> dict:
    cfg = {
        "start_date": start,
        "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "BTC-PERP on Hyperliquid",
        "store_path": str(REPO / "data" / "flint.duckdb"),
        "raw_output_dir": str(STAGING / "raw" / label),
        "include_funding": False,
        "fee_rate": 0.0005,
    }
    result = run_backtest(STRATEGY, cfg)
    return result


def main() -> int:
    is_result = run_window("is", "2024-01-01", "2024-12-31")
    print("IS result:")
    print(f"  oos_sharpe (rf-adj): {is_result['oos_sharpe']:.4f}")
    print(f"  gross IR: {is_result.get('oos_sharpe_gross', 'n/a')}")
    print(f"  trades: {is_result.get('trades_count', 'n/a')}")
    print(f"  ann_return_pct: {is_result.get('annualized_return_pct')}")
    print(f"  ann_vol_pct: {is_result.get('annualized_volatility_pct')}")
    print(f"  turnover_ann: {is_result.get('turnover_annualized')}")
    print(f"  max_dd_pct: {is_result.get('max_drawdown_pct')}")

    oos_result = run_window("oos", "2025-01-01", "2026-01-15")
    print("\nOOS result:")
    print(f"  oos_sharpe (rf-adj): {oos_result['oos_sharpe']:.4f}")
    print(f"  gross IR: {oos_result.get('oos_sharpe_gross', 'n/a')}")
    print(f"  trades: {oos_result.get('trades_count', 'n/a')}")
    print(f"  ann_return_pct: {oos_result.get('annualized_return_pct')}")
    print(f"  ann_vol_pct: {oos_result.get('annualized_volatility_pct')}")
    print(f"  turnover_ann: {oos_result.get('turnover_annualized')}")
    print(f"  max_dd_pct: {oos_result.get('max_drawdown_pct')}")

    (STAGING / "is_result.json").write_text(json.dumps(is_result, indent=2, default=str))
    (STAGING / "prelim_backtest.json").write_text(json.dumps(oos_result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
