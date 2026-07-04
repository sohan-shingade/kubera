"""IS sweep of the 6 pre-registered variants, then OOS on the IS-best.
Bridge ignores strategy_params, so we rewrite __init__ defaults per variant.
"""
import json, re, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/signals/_scratch/_ethrangerev_0625/strategy.py")
TMP = Path("firm/signals/_scratch/_ethrangerev_0625/_variant.py")
SRC = BASE.read_text()

IS = ("2023-11-01", "2025-03-01")
OOS = ("2025-03-01", "2026-03-27")

def patched(z_thr, er_thr):
    s = re.sub(r"er_thr: float = [0-9.]+", f"er_thr: float = {er_thr}", SRC)
    s = re.sub(r"z_thr: float = [0-9.]+", f"z_thr: float = {z_thr}", s)
    return s

def run(z_thr, er_thr, win, tag):
    TMP.write_text(patched(z_thr, er_thr))
    r = run_backtest(TMP, {
        "start_date": win[0], "end_date": win[1],
        "initial_capital": 10_000.0,
        "universe": "ETH-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": f"firm/signals/_scratch/_ethrangerev_0625/raw_{tag}",
        "include_funding": True,
    })
    return r

GRID = [(z, e) for z in (1.5, 2.0) for e in (0.30, 0.40, 0.50)]
rows = []
for z, e in GRID:
    r = run(z, e, IS, f"is_z{z}_e{e}")
    rows.append((z, e, r["oos_sharpe"], r["trades_count"], r["turnover_annualized"], r["max_drawdown_pct"]))
    print(f"IS z={z} er={e}: sharpe={r['oos_sharpe']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.1f} dd={r['max_drawdown_pct']:.1f}")

best = max(rows, key=lambda x: x[2])
print("\nIS-best:", best)
bz, be = best[0], best[1]
ro = run(bz, be, OOS, f"oos_z{bz}_e{be}")
print(f"\nOOS z={bz} er={be}: sharpe={ro['oos_sharpe']:.3f} gross={ro['oos_sharpe_gross']:.3f} "
      f"trades={ro['trades_count']} turn={ro['turnover_annualized']:.1f} dd={ro['max_drawdown_pct']:.1f} "
      f"ret={ro['total_return_pct']:.1f}")
json.dump({"is_rows": rows, "is_best": best, "oos": ro}, open("firm/signals/_scratch/_ethrangerev_0625/_sweep_result.json","w"), indent=2, default=str)
