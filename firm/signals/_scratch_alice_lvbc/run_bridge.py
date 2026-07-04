"""Run the firm bridge on the LVBC strategy: full window + both halves."""
import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

STRAT = Path("firm/signals/_scratch_alice_lvbc/strategy.py")
BASE = {
    "initial_capital": 10_000.0,
    "universe": "SUI-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/signals/_scratch_alice_lvbc/raw",
    "include_funding": True,
}

def run(tag, start, end):
    cfg = dict(BASE, start_date=start, end_date=end)
    r = run_backtest(STRAT, cfg)
    print(f"[{tag}] {start}->{end}  oos={r['oos_sharpe']:.3f} gross={r.get('oos_sharpe_gross')} "
          f"dd={r['max_drawdown_pct']:.2f} turn={r['turnover_annualized']:.1f} "
          f"trades={r['trades_count']} ret%={r['total_return_pct']:.2f}")
    return r

full = run("FULL", "2023-11-01", "2026-03-23")
h1 = run("H1", "2023-11-01", "2025-01-15")
h2 = run("H2", "2025-01-15", "2026-03-23")

Path("firm/signals/_scratch_alice_lvbc/prelim_backtest.json").write_text(json.dumps(full, indent=2))
print("\nSaved FULL to prelim_backtest.json")
