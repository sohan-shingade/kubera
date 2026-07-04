"""IS screen for pre-registered CLV xsect variants. IS window ONLY."""
import json
import sys
from pathlib import Path

import flint
print("flint:", flint.__file__, flush=True)

from orchestrator.flint_bridge import run_backtest

SCRATCH = Path("firm/research/_scratch")
BASE = (SCRATCH / "alice_clvxs_strategy.py").read_text()

UNIVERSE = ("ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, "
            "SUI-PERP, TIA-PERP, XRP-PERP on Hyperliquid")

IS_CFG = {
    "start_date": "2023-11-01",
    "end_date": "2025-05-31",
    "initial_capital": 10_000.0,
    "universe": UNIVERSE,
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/research/_scratch/alice_clvxs_raw",
    "include_funding": True,
}

VARIANTS = [
    {"id": 1, "W": 120, "follow": True,  "rb": 96},
    {"id": 2, "W": 240, "follow": True,  "rb": 96},
    {"id": 3, "W": 480, "follow": True,  "rb": 96},
    {"id": 4, "W": 120, "follow": False, "rb": 96},
    {"id": 5, "W": 240, "follow": False, "rb": 96},
    {"id": 6, "W": 480, "follow": False, "rb": 96},
]

def variant_file(v):
    src = BASE.replace("clv_window_hours: int = 240",
                       f"clv_window_hours: int = {v['W']}")
    src = src.replace("follow: bool = True", f"follow: bool = {v['follow']}")
    src = src.replace("rebalance_hours: int = 96",
                      f"rebalance_hours: int = {v['rb']}")
    p = SCRATCH / f"alice_clvxs_v{v['id']}.py"
    p.write_text(src)
    return p

results = []
for v in VARIANTS:
    p = variant_file(v)
    try:
        r = run_backtest(p, dict(IS_CFG))
        row = {**v,
               "oos_sharpe": r["oos_sharpe"],
               "gross": r["oos_sharpe_gross"],
               "trades": r["trades_count"],
               "ret_pct": r["total_return_pct"],
               "maxdd": r["max_drawdown_pct"],
               "turnover": r["turnover_annualized"]}
    except Exception as e:
        row = {**v, "error": str(e)[:300]}
    print(json.dumps(row), flush=True)
    results.append(row)

(SCRATCH / "alice_clvxs_is.json").write_text(json.dumps(results, indent=2))
print("DONE", flush=True)
