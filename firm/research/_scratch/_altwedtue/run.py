import json, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

UNIV = ("7-alt panel: ARB-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, XRP-PERP, "
        "INJ-PERP, OP-PERP on Hyperliquid")
base = Path("firm/research/_scratch/_altwedtue")

def go(start, end, tag):
    cfg = {
        "start_date": start,
        "end_date": end,
        "initial_capital": 10_000.0,
        "universe": UNIV,
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(base / "raw"),
        "include_funding": True,
    }
    r = run_backtest(base / "strategy.py", cfg)
    print(f"[{tag}] {start}->{end} oos={r['oos_sharpe']:.3f} gross={r.get('oos_sharpe_gross')} "
          f"trades={r['trades_count']} turn={r['turnover_annualized']:.1f} dd={r['max_drawdown_pct']:.1f} "
          f"ret={r['total_return_pct']:.1f}")
    return r

full = go("2023-11-01", "2026-03-10", "FULL")
go("2023-11-01", "2025-01-01", "IS")
go("2025-01-01", "2026-03-10", "OOS")
json.dump(full, open(base / "prelim_backtest.json", "w"), indent=2)
print("saved prelim_backtest.json")
