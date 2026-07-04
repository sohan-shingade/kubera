"""IS screen for pre-registered alt-BAC variants. IS window ONLY (2023-11-01 -> 2025-05-31)."""
import json
from pathlib import Path

import flint
print("flint:", flint.__file__, flush=True)

from orchestrator.flint_bridge import run_backtest

SCRATCH = Path("firm/research/_scratch")
BASE = (SCRATCH / "alice_altbac_strategy.py").read_text()

UNIVERSE = ("ARB-PERP, AVAX-PERP, BNB-PERP, BONK-PERP, DOGE-PERP, INJ-PERP, "
            "JUP-PERP, LINK-PERP, OP-PERP, PYTH-PERP, RENDER-PERP, SEI-PERP, "
            "SUI-PERP, TIA-PERP, WIF-PERP, XRP-PERP on Hyperliquid")

IS_CFG = {
    "start_date": "2023-11-01",
    "end_date": "2025-05-31",
    "initial_capital": 10_000.0,
    "universe": UNIVERSE,
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/research/_scratch/alice_altbac_raw",
    "include_funding": True,
}

# CAP 4 pre-registered variants. PRIMARY = id 1.
VARIANTS = [
    {"id": 1, "W": 90,  "K": 3},
    {"id": 2, "W": 60,  "K": 3},
    {"id": 3, "W": 120, "K": 3},
    {"id": 4, "W": 90,  "K": 4},
]

def variant_file(v):
    src = BASE.replace("corr_window_days: int = 90", f"corr_window_days: int = {v['W']}")
    src = src.replace("n_legs: int = 3", f"n_legs: int = {v['K']}")
    p = SCRATCH / f"alice_altbac_v{v['id']}.py"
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

(SCRATCH / "alice_altbac_is.json").write_text(json.dumps(results, indent=2))
print("DONE", flush=True)
