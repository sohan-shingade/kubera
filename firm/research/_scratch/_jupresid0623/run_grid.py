"""Pre-registered grid: formation{12,18,24} x z{0.75,1.0}; beta_window=168, hold=24, gross=0.30 FIXED.
6 cells. Writes a temp strategy per cell (params baked into __init__ defaults), bridges each."""
import json, re, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

HERE = Path("firm/research/_scratch/_jupresid0623")
BASE = (HERE / "strategy.py").read_text()
UNIV = ("JUP-PERP, ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, "
        "LINK-PERP, OP-PERP, XRP-PERP on Hyperliquid")

def make(formation: int, z: float) -> Path:
    src = BASE
    src = re.sub(r"formation: int = \d+", f"formation: int = {formation}", src)
    src = re.sub(r"z_threshold: float = [\d.]+", f"z_threshold: float = {z}", src)
    p = HERE / f"_tmp_F{formation}_z{z}.py"
    p.write_text(src)
    return p

def run(p: Path, start: str, end: str, tag: str) -> dict:
    cfg = {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0, "universe": UNIV,
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(HERE / "raw"),
        "include_funding": True,
    }
    return run_backtest(p, cfg)

if __name__ == "__main__":
    START, END = "2024-02-01", "2026-03-20"
    rows = []
    for formation in (12, 18, 24):
        for z in (0.75, 1.0):
            p = make(formation, z)
            r = run(p, START, END, f"F{formation}z{z}")
            rows.append((formation, z, r["oos_sharpe"], r["oos_sharpe_gross"],
                         r["trades_count"], r["max_drawdown_pct"], r["turnover_annualized"]))
            print(f"F{formation:2d} z{z:.2f} | net {r['oos_sharpe']:+.3f} "
                  f"gross {r['oos_sharpe_gross']:+.3f} | trades {r['trades_count']:4d} "
                  f"dd {r['max_drawdown_pct']:7.2f} turn {r['turnover_annualized']:6.1f}", flush=True)
    json.dump(rows, open(HERE / "grid_results.json", "w"), indent=1)
    print("\nbest by net:", max(rows, key=lambda x: x[2]))
