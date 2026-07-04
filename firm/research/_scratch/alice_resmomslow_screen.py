"""IS-only bridge screen of the 4 pre-registered AltResidualMomentumSlow variants.

Pre-reg: alice_2026-06-12_resmomslow_prereg.md
  v1: hold 168h, band 4
  v2: hold 168h, band 5
  v3: hold 336h, band 2 (no hysteresis)
  v4: hold 240h, band 4
IS window: 2023-11-01 -> 2025-05-31.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
from orchestrator.flint_bridge import run_backtest

SRC = Path("firm/research/_scratch/alice_resmomslow_strategy.py").read_text()
UNIVERSE = (
    "ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, SUI-PERP, "
    "TIA-PERP, WIF-PERP, XRP-PERP on Hyperliquid"
)

VARIANTS = [
    {"id": "v1", "hold_hours": 168, "exit_band": 4},
    {"id": "v2", "hold_hours": 168, "exit_band": 5},
    {"id": "v3", "hold_hours": 336, "exit_band": 2},
    {"id": "v4", "hold_hours": 240, "exit_band": 4},
]

out = {}
for v in VARIANTS:
    src = re.sub(r"hold_hours: int = \d+", f"hold_hours: int = {v['hold_hours']}", SRC)
    src = re.sub(r"exit_band: int = \d+", f"exit_band: int = {v['exit_band']}", src)
    p = Path(f"firm/research/_scratch/alice_resmomslow_{v['id']}.py")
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
                "raw_output_dir": "firm/research/_scratch/alice_resmomslow_raw",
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

Path("firm/research/_scratch/alice_resmomslow_is.json").write_text(json.dumps(out, indent=2))
