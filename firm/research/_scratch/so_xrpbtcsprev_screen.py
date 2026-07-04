"""IS/OOS screen for pre-registered XRP-BTC spread reversion (bridge runs).

Pre-registered (so_2026-06-11_xrpbtcsprev_prereg.md): 2 variants,
entry_z in {1.5, 2.0}. Clean window only (BTC venue-dup avoidance).
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from orchestrator.flint_bridge import run_backtest

STAGING = Path("firm/signals/_staging_so_xrpbtcsprev")
BASE = (STAGING / "strategy.py").read_text()

WINDOW = sys.argv[1] if len(sys.argv) > 1 else "is"
if WINDOW == "is":
    start, end = "2023-11-01", "2025-01-31"
elif WINDOW == "oos":
    start, end = "2025-02-01", "2025-10-25"
else:  # full
    start, end = "2023-11-01", "2025-10-25"

variants = [1.5, 2.0]
if len(sys.argv) > 2:
    variants = [float(sys.argv[2])]

for z in variants:
    code = re.sub(r"entry_z: float = [\d.]+", f"entry_z: float = {z}", BASE)
    vpath = STAGING / f"variant_z{z:g}.py"
    vpath.write_text(code)
    result = run_backtest(
        vpath,
        {
            "start_date": start,
            "end_date": end,
            "initial_capital": 10_000.0,
            "universe": "XRP-PERP, BTC-PERP on Hyperliquid",
            "store_path": "data/flint.duckdb",
            "raw_output_dir": str(STAGING / f"raw_{WINDOW}"),
            "include_funding": True,
        },
    )
    print(
        f"{WINDOW} z={z}: rf-adj {result['oos_sharpe']:.3f} "
        f"gross {result['oos_sharpe_gross']:.3f} trades {result['trades_count']} "
        f"maxdd {result['max_drawdown_pct']:.1f}% turn {result['turnover_annualized']:.1f}x "
        f"ret {result['total_return_pct']:.1f}%"
    )
    (STAGING / f"result_{WINDOW}_z{z:g}.json").write_text(json.dumps(result, indent=2))
