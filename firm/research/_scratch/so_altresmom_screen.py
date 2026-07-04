"""IS-only bridge screen of the 4 pre-registered AltResidualMomentum variants.

Pre-reg: so_2026-06-12_altresmom_prereg.md
  v1: formation 30d, hold 96h
  v2: formation 30d, hold 168h
  v3: formation 60d, hold 96h
  v4: formation 60d, hold 168h
IS window: 2023-11-01 -> 2025-05-31.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from orchestrator.flint_bridge import run_backtest

SRC = Path("firm/research/_scratch/so_altresmom_strategy.py").read_text()
UNIVERSE = (
    "ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, SUI-PERP, "
    "TIA-PERP, WIF-PERP, XRP-PERP on Hyperliquid"
)

VARIANTS = [
    {"id": "v1", "formation_days": 30, "hold_hours": 96},
    {"id": "v2", "formation_days": 30, "hold_hours": 168},
    {"id": "v3", "formation_days": 60, "hold_hours": 96},
    {"id": "v4", "formation_days": 60, "hold_hours": 168},
]

out = {}
for v in VARIANTS:
    src = re.sub(r"formation_days: int = \d+", f"formation_days: int = {v['formation_days']}", SRC)
    src = re.sub(r"hold_hours: int = \d+", f"hold_hours: int = {v['hold_hours']}", src)
    p = Path(f"firm/research/_scratch/so_altresmom_{v['id']}.py")
    p.write_text(src)
    try:
        r = run_backtest(
            p,
            {
                "start_date": "2023-11-01",
                "end_date": "2025-05-31",
                "initial_capital": 10_000.0,
                "universe": UNIVERSE,
                "store_path": "data/flint.duckdb",
                "raw_output_dir": "firm/research/_scratch/so_altresmom_raw",
                "include_funding": True,
            },
        )
        out[v["id"]] = {
            "net": r["oos_sharpe"],
            "gross": r["oos_sharpe_gross"],
            "trades": r["trades_count"],
            "turnover": r["turnover_annualized"],
            "maxdd": r["max_drawdown_pct"],
            "totret": r["total_return_pct"],
        }
    except Exception as e:
        out[v["id"]] = {"error": str(e)[:300]}
    print(v["id"], "->", json.dumps(out[v["id"]]), flush=True)

Path("firm/research/_scratch/so_altresmom_is_screen.json").write_text(json.dumps(out, indent=2))
print("DONE")
