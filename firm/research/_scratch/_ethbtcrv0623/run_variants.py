"""Run the 6 pre-registered ETH/BTC rel-val variants through the bridge.

For each: full-window (submission) Sharpe + IS-half + OOS-half, to enforce the
'both halves positive' honesty check. Edits __init__ defaults per variant
(bridge instantiates with defaults; it ignores strategy_params)."""
import json
import re
from pathlib import Path

from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_ethbtcrv0623/strategy.py")
SRC = BASE.read_text()
TMP = Path("firm/research/_scratch/_ethbtcrv0623/_variant.py")

UNIVERSE = "ETH-PERP, BTC-PERP on Hyperliquid"
COMMON = dict(initial_capital=10_000.0, universe=UNIVERSE,
              store_path="data/flint.duckdb", include_funding=True,
              raw_output_dir="firm/research/_scratch/_ethbtcrv0623/raw")

WINDOWS = {
    "full": ("2023-11-01", "2026-03-25"),
    "is":   ("2023-11-01", "2025-08-31"),
    "oos":  ("2025-09-01", "2026-03-25"),
}


def make_variant(lookback, entry_z):
    code = re.sub(r"lookback: int = \d+", f"lookback: int = {lookback}", SRC)
    code = re.sub(r"entry_z: float = [\d.]+", f"entry_z: float = {entry_z}", code)
    TMP.write_text(code)


def run_one(win):
    s, e = WINDOWS[win]
    cfg = dict(COMMON, start_date=s, end_date=e)
    r = run_backtest(TMP, cfg)
    return dict(sharpe=round(r["oos_sharpe"], 3), gross=round(r["oos_sharpe_gross"], 3),
                trades=r["trades_count"], turn=round(r["turnover_annualized"], 1),
                dd=round(r["max_drawdown_pct"], 1), ret=round(r["total_return_pct"], 1))


results = []
for L in (168, 336):
    for z in (1.0, 1.5, 2.0):
        make_variant(L, z)
        row = {"L": L, "z": z}
        for win in ("full", "is", "oos"):
            try:
                row[win] = run_one(win)
            except Exception as ex:
                row[win] = {"err": str(ex)[:120]}
        results.append(row)
        print(json.dumps(row))

Path("firm/research/_scratch/_ethbtcrv0623/variants_result.json").write_text(
    json.dumps(results, indent=2))
print("DONE")
