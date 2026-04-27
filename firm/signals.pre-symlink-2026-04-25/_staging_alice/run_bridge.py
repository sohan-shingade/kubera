"""Run the strategy through the Kubera bridge for IS and OOS windows.
Single-market universe: SOL-PERP on Hyperliquid (FundingSlopeReversion uses
ctx.get_funding_rate, no cross-asset candle access needed).
"""
import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

STRAT = Path('firm/signals/_staging_alice/strategy.py')
STORE = 'data/flint.duckdb'
RAW = Path('firm/signals/_staging_alice/raw')
RAW.mkdir(parents=True, exist_ok=True)

UNIVERSE = "SOL-PERP on Hyperliquid"


def go(label, start, end):
    cfg = {
        "start_date": start,
        "end_date":   end,
        "initial_capital": 10000.0,
        "universe": UNIVERSE,
        "store_path": STORE,
        "raw_output_dir": str(RAW / label),
        "include_funding": True,
        "funding_venue": "hyperliquid",
    }
    print(f"\n=== {label}  {start} -> {end} ===")
    r = run_backtest(STRAT, cfg)
    keys = ["oos_sharpe", "oos_sharpe_gross", "trades_count",
            "turnover_annualized", "max_drawdown_pct", "total_return_pct",
            "transaction_costs_bps"]
    for k in keys:
        print(f"  {k}: {r.get(k)}")
    return r


is_r  = go("IS",  "2023-11-01", "2025-04-30")
oos_r = go("OOS", "2025-05-01", "2026-01-15")

print("\n=== Summary ===")
print(f"IS  Sharpe (rf-adj): {is_r['oos_sharpe']:.3f}   trades: {is_r['trades_count']}")
print(f"OOS Sharpe (rf-adj): {oos_r['oos_sharpe']:.3f}   trades: {oos_r['trades_count']}")

out = Path('firm/signals/_staging_alice/prelim_backtest.json')
out.write_text(json.dumps(oos_r, indent=2))
print(f"saved {out}")
