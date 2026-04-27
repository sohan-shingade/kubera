"""Run the staged single-variant Strategy through the bridge on the OOS window.
Save the bridge result to prelim_backtest.json under firm/signals/_staging_alice/.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from orchestrator.flint_bridge import run_backtest

REPO = Path(__file__).resolve().parents[2]
STAGING = REPO / "firm" / "signals" / "_staging_alice"
STRAT = STAGING / "strategy.py"

START = "2023-11-15"
END = "2026-01-15"


def main() -> None:
    raw_dir = STAGING / "raw"
    if raw_dir.exists():
        shutil.rmtree(raw_dir)
    raw_dir.mkdir()
    cfg = {
        "start_date": START,
        "end_date": END,
        "initial_capital": 10_000.0,
        "universe": "SOL-PERP on Hyperliquid",
        "store_path": str(REPO / "data" / "flint.duckdb"),
        "raw_output_dir": str(raw_dir),
        "include_funding": False,
    }
    r = run_backtest(STRAT, cfg)
    print(
        f"OOS_rfadj={r['oos_sharpe']:+.3f}  "
        f"gross={r['oos_sharpe_gross']:+.3f}  "
        f"trades={r['trades_count']:4d}  "
        f"turnover={r['turnover_annualized']:.1f}  "
        f"ret={r['total_return_pct']:+.1f}%  "
        f"DD={r['max_drawdown_pct']:.2f}%"
    )
    out = STAGING / "prelim_backtest.json"
    out.write_text(json.dumps(r, indent=2, default=str))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
