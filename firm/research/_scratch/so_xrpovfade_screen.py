"""IS screen for pre-registered XRP overreaction-fade variants (bridge runs).

Pre-registered (so_2026-06-11_xrpoverfade_prereg.md): 4 variants,
z_enter in {2.0, 2.5} x hold_h in {24, 48}. IS window only.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from orchestrator.flint_bridge import run_backtest

STAGING = Path("firm/signals/_staging_so_xrpovfade")
BASE = (STAGING / "strategy.py").read_text()

WINDOW = sys.argv[1] if len(sys.argv) > 1 else "is"
if WINDOW == "is":
    start, end = "2023-11-01", "2025-03-31"
elif WINDOW == "oos":
    start, end = "2025-04-01", "2026-03-10"
else:  # full
    start, end = "2023-11-01", "2026-03-10"

variants = [(2.0, 24), (2.0, 48), (2.5, 24), (2.5, 48)]
if len(sys.argv) > 2:  # single variant: screen.py oos 2.0 48
    variants = [(float(sys.argv[2]), int(sys.argv[3]))]

for z, hold in variants:
    code = re.sub(r"z_enter: float = [\d.]+", f"z_enter: float = {z}", BASE)
    code = re.sub(r"hold_h: int = \d+", f"hold_h: int = {hold}", code)
    vpath = STAGING / f"variant_z{z:g}_h{hold}.py"
    vpath.write_text(code)
    result = run_backtest(
        vpath,
        {
            "start_date": start,
            "end_date": end,
            "initial_capital": 10_000.0,
            "universe": "XRP-PERP on Hyperliquid",
            "store_path": "data/flint.duckdb",
            "raw_output_dir": str(STAGING / f"raw_{WINDOW}"),
            "include_funding": True,
        },
    )
    print(
        f"{WINDOW} z={z} hold={hold}: rf-adj {result['oos_sharpe']:.3f} "
        f"gross {result['oos_sharpe_gross']:.3f} trades {result['trades_count']} "
        f"maxdd {result['max_drawdown_pct']:.1f}% turn {result['turnover_annualized']:.1f}x "
        f"ret {result['total_return_pct']:.1f}%"
    )
    (STAGING / f"result_{WINDOW}_z{z:g}_h{hold}.json").write_text(json.dumps(result, indent=2))
