"""Full-window run-set of the single surviving AltResidualMomentumSlow variant.

Pre-reg: alice_2026-06-12_resmomslow_prereg.md — FIVE runs, 2023-11-01 ->
2026-03-13; median net oos_sharpe run becomes prelim_backtest.json.
Usage: python3.14 alice_resmomslow_full.py <variant_py>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from orchestrator.flint_bridge import run_backtest

variant = Path(sys.argv[1])
UNIVERSE = (
    "ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, SUI-PERP, "
    "TIA-PERP, WIF-PERP, XRP-PERP on Hyperliquid"
)

runs = []
for i in range(5):
    r = run_backtest(
        variant,
        {
            "start_date": "2023-11-01",
            "end_date": "2026-03-13",
            "initial_capital": 10_000.0,
            "universe": UNIVERSE,
            "store_path": "data/flint.duckdb",
            "raw_output_dir": f"firm/research/_scratch/alice_resmomslow_raw/full_run{i}",
            "include_funding": True,
        },
    )
    runs.append(r)
    print(
        f"run{i}: net={r['oos_sharpe']:.4f} gross={r['oos_sharpe_gross']:.4f} "
        f"trades={r['trades_count']} turn={r['turnover_annualized']:.2f} "
        f"dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}",
        flush=True,
    )

nets = sorted(range(5), key=lambda i: runs[i]["oos_sharpe"])
med = nets[2]
spread = runs[nets[-1]]["oos_sharpe"] - runs[nets[0]]["oos_sharpe"]
print(f"MEDIAN run = run{med}, net {runs[med]['oos_sharpe']:.4f}; spread {spread:.4f}")

Path("firm/research/_scratch/alice_resmomslow_full_runs.json").write_text(
    json.dumps({"runs": runs, "median_run_index": med, "spread": spread}, indent=2)
)
Path("firm/research/_scratch/alice_resmomslow_prelim.json").write_text(
    json.dumps(runs[med], indent=2)
)
