"""Single fresh-process full-window run (cross-process fill-RNG spread check).
Usage: python3.14 alice_resmomslow_once.py <run_tag>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from orchestrator.flint_bridge import run_backtest

tag = sys.argv[1]
r = run_backtest(
    Path("firm/research/_scratch/alice_resmomslow_v4.py"),
    {
        "start_date": "2023-11-01",
        "end_date": "2026-03-13",
        "initial_capital": 10_000.0,
        "universe": (
            "ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, SUI-PERP, "
            "TIA-PERP, WIF-PERP, XRP-PERP on Hyperliquid"
        ),
        "store_path": "data/flint.duckdb",
        "raw_output_dir": f"firm/research/_scratch/alice_resmomslow_raw/proc_{tag}",
        "include_funding": True,
    },
)
print(
    f"{tag}: net={r['oos_sharpe']:.4f} gross={r['oos_sharpe_gross']:.4f} "
    f"trades={r['trades_count']} turn={r['turnover_annualized']:.2f} "
    f"dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}"
)
Path(f"firm/research/_scratch/alice_resmomslow_proc_{tag}.json").write_text(
    json.dumps(r, indent=2)
)
