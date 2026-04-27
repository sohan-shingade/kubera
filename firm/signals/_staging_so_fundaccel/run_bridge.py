"""Run the bridge on strategy.py for IS+OOS spans, save prelim_backtest.json."""
from __future__ import annotations

import json
from pathlib import Path

from orchestrator.flint_bridge import run_backtest

STAGE = Path(__file__).resolve().parent
STRAT = STAGE / "strategy.py"

# Pre-registered windows (frozen 2026-04-26, BEFORE looking at OOS data).
# IS:  2024-01-01 → 2025-06-30  (broader bear+chop coverage of crypto cycle)
# OOS: 2025-07-01 → 2026-01-21  (>= 90d before today 2026-04-26)
IS_START, IS_END = "2024-01-01", "2025-06-30"
OOS_START, OOS_END = "2025-07-01", "2026-01-21"

# Multi-market universe forces the Python BacktestContext path so that the
# strategy's ctx.get_funding_rates(...) call returns real history. BTC-PERP
# is included as a "ride-along" market — strategy code only acts on ETH-PERP.
COMMON = {
    "initial_capital": 10_000.0,
    "universe": "ETH-PERP, BTC-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "include_funding": True,
}


def run(tag: str, start: str, end: str) -> dict:
    cfg = dict(COMMON)
    cfg["start_date"] = start
    cfg["end_date"] = end
    cfg["raw_output_dir"] = str(STAGE / f"raw_{tag}")
    res = run_backtest(STRAT, cfg)
    print(
        f"[{tag}] {start}..{end}  "
        f"oos_sharpe={res['oos_sharpe']:.4f}  "
        f"gross_ir={res.get('oos_sharpe_gross', float('nan')):.4f}  "
        f"trades={res['trades_count']}  "
        f"turnover={res['turnover_annualized']:.2f}  "
        f"ret%={res['total_return_pct']:.2f}  "
        f"dd%={res['max_drawdown_pct']:.2f}"
    )
    return res


if __name__ == "__main__":
    is_res = run("is", IS_START, IS_END)
    oos_res = run("oos", OOS_START, OOS_END)

    # Save the OOS run as prelim_backtest.json — that's what the reviewer reproduces.
    (STAGE / "prelim_backtest.json").write_text(json.dumps(oos_res, indent=2, default=str))
    (STAGE / "is_backtest.json").write_text(json.dumps(is_res, indent=2, default=str))
    print("wrote prelim_backtest.json (= OOS run)")
