"""Scan the 8 pre-registered SEI high-vol-reversion variants through the bridge."""
import re, json, itertools
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

HERE = Path("firm/research/_scratch/_seihvrev0629")
BASE = (HERE / "strategy.py").read_text()
WINDOW = {"start_date": "2023-11-01", "end_date": "2026-03-31"}

def make_variant(z_lb, gate_pct, hold):
    t = BASE
    t = re.sub(r"z_lb: int = \d+,", f"z_lb: int = {z_lb},", t)
    t = re.sub(r"gate_pct: float = [\d.]+,", f"gate_pct: float = {gate_pct},", t)
    t = re.sub(r"hold: int = \d+,", f"hold: int = {hold},", t)
    p = HERE / f"_v_{z_lb}_{int(gate_pct*100)}_{hold}.py"
    p.write_text(t)
    return p

def run(p, start, end):
    r = run_backtest(p, {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "SEI-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(HERE / "raw"),
        "include_funding": False,
    })
    return r

rows = []
for z_lb, gate_pct, hold in itertools.product([6, 12], [0.60, 0.70], [12, 24]):
    p = make_variant(z_lb, gate_pct, hold)
    try:
        r = run(p, WINDOW["start_date"], WINDOW["end_date"])
        rows.append((z_lb, gate_pct, hold, r["oos_sharpe"], r["oos_sharpe_gross"],
                     r["trades_count"], r["turnover_annualized"], r["max_drawdown_pct"]))
        print(f"zlb{z_lb} gate{gate_pct} H{hold}: rfSharpe={r['oos_sharpe']:.3f} "
              f"gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} "
              f"turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f}")
    except Exception as e:
        print(f"zlb{z_lb} gate{gate_pct} H{hold}: ERROR {e}")

rows.sort(key=lambda x: x[3], reverse=True)
print("\n=== ranked by rf-adj Sharpe ===")
for r in rows:
    print(r)
(HERE / "scan_results.json").write_text(json.dumps(rows, indent=2))
