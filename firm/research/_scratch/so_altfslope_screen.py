"""IS-only bridge screen of the 4 pre-registered AltFundingSlopeFollow variants.

Pre-reg: so_2026-06-12_altfslope_prereg.md
  v1: hold=24h, raw slope
  v2: hold=48h, raw slope
  v3: hold=24h, z-scored slope (z_window=720h)
  v4: hold=48h, z-scored slope (z_window=720h)
IS window: 2023-11-01 -> 2025-05-31. Full-window bridge run happens once,
for the single surviving variant only.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from orchestrator.flint_bridge import run_backtest

SRC = Path("firm/research/_scratch/so_altfslope_strategy.py").read_text()
UNIVERSE = (
    "ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, SUI-PERP, "
    "TIA-PERP, XRP-PERP on Hyperliquid"
)

VARIANTS = [
    {"id": "v1", "hold_hours": 24, "z_window_hours": 0},
    {"id": "v2", "hold_hours": 48, "z_window_hours": 0},
    {"id": "v3", "hold_hours": 24, "z_window_hours": 720},
    {"id": "v4", "hold_hours": 48, "z_window_hours": 720},
]

out = {}
for v in VARIANTS:
    src = re.sub(r"hold_hours: int = \d+", f"hold_hours: int = {v['hold_hours']}", SRC)
    src = re.sub(r"z_window_hours: int = \d+", f"z_window_hours: int = {v['z_window_hours']}", src)
    p = Path(f"firm/research/_scratch/so_altfslope_{v['id']}.py")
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
                "raw_output_dir": "firm/research/_scratch/so_altfslope_raw",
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

Path("firm/research/_scratch/so_altfslope_is_screen.json").write_text(json.dumps(out, indent=2))
print("DONE")
