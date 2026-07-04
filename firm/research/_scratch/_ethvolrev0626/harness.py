"""Bridge-test the 6 pre-registered variants. Print IS-half, OOS-half, full Sharpe."""
import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_ethvolrev0626/strategy.py")
TMP = Path("firm/research/_scratch/_ethvolrev0626/_variant.py")
SRC = BASE.read_text()

VARIANTS = [(e, h) for e in (1.5, 2.0, 2.5) for h in (6, 12)]  # 6, pre-registered

WIN = {
    "IS":   ("2023-11-01", "2025-07-01"),
    "OOS":  ("2025-07-01", "2026-03-15"),
    "FULL": ("2023-11-01", "2026-03-15"),
}

def make_variant(z_entry, hold):
    s = SRC.replace("z_entry: float = 2.0,", f"z_entry: float = {z_entry},")
    s = s.replace("hold: int = 12,", f"hold: int = {hold},")
    TMP.write_text(s)

def run(win):
    s, e = WIN[win]
    r = run_backtest(TMP, {
        "start_date": s, "end_date": e,
        "initial_capital": 10_000.0,
        "universe": "ETH-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "resolution_s": 3600,
        "include_funding": True,
        "funding_venue": "hyperliquid",
        "raw_output_dir": "firm/research/_scratch/_ethvolrev0626/raw",
    })
    return r

print(f"{'z_entry/hold':14} {'IS':>7} {'OOS':>7} {'FULL':>7} {'OOStr':>6} {'depl%':>6}")
results = {}
for e, h in VARIANTS:
    make_variant(e, h)
    row = {}
    for win in ("IS", "OOS", "FULL"):
        try:
            row[win] = run(win)
        except Exception as ex:
            row[win] = {"oos_sharpe": None, "err": str(ex)[:60]}
    isS = row["IS"].get("oos_sharpe")
    ooS = row["OOS"].get("oos_sharpe")
    fuS = row["FULL"].get("oos_sharpe")
    tr = row["OOS"].get("trades_count")
    # deployment proxy from full
    depl = row["FULL"].get("deployment_fraction") or row["FULL"].get("time_in_market")
    def f(x): return f"{x:7.2f}" if isinstance(x, (int, float)) else f"{str(x):>7}"
    print(f"e{e}/h{h:<2}      {f(isS)} {f(ooS)} {f(fuS)} {str(tr):>6} {str(depl):>6}")
    results[f"e{e}_h{h}"] = {k: {kk: row[k].get(kk) for kk in ("oos_sharpe","oos_sharpe_gross","trades_count")} for k in row}

Path("firm/research/_scratch/_ethvolrev0626/scan.json").write_text(json.dumps(results, indent=2, default=str))
print("saved scan.json")
