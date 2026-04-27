"""Sanity-check the strategy via the firm bridge before submission.

Runs both windows the reviewer will care about:
  - IS window: 2023-12-01 -> 2024-11-30 (12 months)
  - OOS window: 2024-12-01 -> 2026-01-26 (~14 months, end >= 90d before today)

The OOS run is what gets written to prelim_backtest.json (the file the
reviewer's Gate B re-runs). The IS run is referenced in
signal.json.preliminary_stats.in_sample_sharpe.
"""
import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

STAGING = Path("firm/signals/_staging_rws_ethbtc")
strat_path = STAGING / "strategy.py"

UNIVERSE = "ETH-PERP, BTC-PERP on Hyperliquid"
STORE = "data/flint.duckdb"

is_cfg = {
    "start_date": "2023-12-01",
    "end_date":   "2024-11-30",
    "initial_capital": 10_000.0,
    "universe": UNIVERSE,
    "store_path": STORE,
    "raw_output_dir": str(STAGING / "raw_is"),
    "include_funding": False,
}
oos_cfg = {
    "start_date": "2024-12-01",
    "end_date":   "2026-01-26",
    "initial_capital": 10_000.0,
    "universe": UNIVERSE,
    "store_path": STORE,
    "raw_output_dir": str(STAGING / "raw"),
    "include_funding": False,
}

is_res = run_backtest(strat_path, is_cfg)
print("=== IS run ===")
print(f"  oos_sharpe (rf-adj): {is_res['oos_sharpe']:.4f}")
print(f"  oos_sharpe_gross:    {is_res['oos_sharpe_gross']:.4f}")
print(f"  trades:              {is_res['trades_count']}")
print(f"  turnover_annualized: {is_res['turnover_annualized']:.2f}")
print(f"  max_dd_pct:          {is_res['max_drawdown_pct']:.2f}")
print(f"  total_return_pct:    {is_res['total_return_pct']:.2f}")
print(f"  period:              {is_res['oos_period']}")

oos_res = run_backtest(strat_path, oos_cfg)
print("=== OOS run (this becomes prelim_backtest.json) ===")
print(f"  oos_sharpe (rf-adj): {oos_res['oos_sharpe']:.4f}")
print(f"  oos_sharpe_gross:    {oos_res['oos_sharpe_gross']:.4f}")
print(f"  trades:              {oos_res['trades_count']}")
print(f"  turnover_annualized: {oos_res['turnover_annualized']:.2f}")
print(f"  max_dd_pct:          {oos_res['max_drawdown_pct']:.2f}")
print(f"  total_return_pct:    {oos_res['total_return_pct']:.2f}")
print(f"  period:              {oos_res['oos_period']}")

(STAGING / "prelim_backtest.json").write_text(json.dumps(oos_res, indent=2, default=str))
(STAGING / "is_backtest.json").write_text(json.dumps(is_res, indent=2, default=str))
print()
print("Wrote prelim_backtest.json (OOS) + is_backtest.json (IS).")
