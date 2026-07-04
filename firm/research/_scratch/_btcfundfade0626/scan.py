"""IS variant scan: rewrite strategy.py __init__ defaults per variant, run the
REAL bridge run_backtest on the frozen IS window, pick best by rf-adj Sharpe."""
import json
import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_btcfundfade0626/strategy.py")
SRC = BASE.read_text()

VARIANTS = [(168, 1.0), (336, 1.0), (168, 1.5), (336, 1.5)]
CFG = {
    "start_date": "2023-11-01",
    "end_date": "2025-03-28",
    "initial_capital": 10_000.0,
    "universe": "BTC-PERP, ETH-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "include_funding": True,
    "raw_output_dir": "firm/research/_scratch/_btcfundfade0626/raw_is",
}


def patched(src, lb, ze):
    src = re.sub(r"lookback: int = \d+", f"lookback: int = {lb}", src)
    src = re.sub(r"entry_z: float = [\d.]+", f"entry_z: float = {ze}", src)
    return src


rows = []
for lb, ze in VARIANTS:
    BASE.write_text(patched(SRC, lb, ze))
    r = run_backtest(BASE, CFG)
    rows.append((lb, ze, r["oos_sharpe"], r["oos_sharpe_gross"], r["trades_count"],
                 r["turnover_annualized"], r["max_drawdown_pct"], r["total_return_pct"]))
    print(f"lb={lb} ze={ze} | IS rf-adj={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} "
          f"trades={r['trades_count']} turn={r['turnover_annualized']:.1f} "
          f"dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}")

BASE.write_text(SRC)  # restore to default (336,1.0) until we lock the winner
best = max(rows, key=lambda x: x[2])
print("\nBEST by IS rf-adj Sharpe:", best)
Path("firm/research/_scratch/_btcfundfade0626/scan_is.json").write_text(json.dumps(rows, indent=2))
