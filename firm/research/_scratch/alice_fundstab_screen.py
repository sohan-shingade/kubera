"""IS-only bridge screen of the 4 pre-registered FundingStabilityLS variants.

Pre-reg: alice_2026-06-12_fundstab_prereg.md
  v1: W=168h K=2 / v2: W=168h K=3 / v3: W=336h K=2 / v4: W=336h K=3
IS window: 2023-11-01 -> 2025-05-31.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, ".")
import flint
print("flint:", flint.__file__, flush=True)
from orchestrator.flint_bridge import run_backtest

SRC = Path("firm/research/_scratch/alice_fundstab_strategy.py").read_text()
UNIVERSE = (
    "ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, SUI-PERP, "
    "TIA-PERP, WIF-PERP, XRP-PERP on Hyperliquid"
)

VARIANTS = [
    {"id": "v1", "vol_window_hours": 168, "n_legs": 2},
    {"id": "v2", "vol_window_hours": 168, "n_legs": 3},
    {"id": "v3", "vol_window_hours": 336, "n_legs": 2},
    {"id": "v4", "vol_window_hours": 336, "n_legs": 3},
]

out = {}
for v in VARIANTS:
    src = re.sub(r"vol_window_hours: int = \d+", f"vol_window_hours: int = {v['vol_window_hours']}", SRC)
    src = re.sub(r"n_legs: int = \d+", f"n_legs: int = {v['n_legs']}", src)
    p = Path(f"firm/research/_scratch/alice_fundstab_{v['id']}.py")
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
                "raw_output_dir": "firm/research/_scratch/alice_fundstab_raw",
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

Path("firm/research/_scratch/alice_fundstab_is.json").write_text(json.dumps(out, indent=2))
