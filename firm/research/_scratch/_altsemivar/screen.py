"""IS/OOS screen for AltSemivarBounce — 4 pre-registered variants.

2 markets (BNB primary, DOGE secondary) x hi in {0.55, 0.60}, W336 long-only.
Full window 2023-11-01 -> 2026-03-15; bridge reports internal-split oos_sharpe.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from orchestrator.flint_bridge import run_backtest

SCRATCH = Path(__file__).resolve().parent
BASE = (SCRATCH / "strategy.py").read_text()

VARIANTS = [
    ("BNB", 0.55), ("BNB", 0.60),
    ("DOGE", 0.55), ("DOGE", 0.60),
]


def make(market: str, hi: float) -> str:
    src = re.sub(r'EXEC_MARKET = "BNB-PERP"', f'EXEC_MARKET = "{market}-PERP"', BASE)
    src = re.sub(r"hi: float = 0\.55", f"hi: float = {hi}", src)
    return src


def main():
    results = {}
    for market, hi in VARIANTS:
        key = f"{market}_{hi}"
        path = SCRATCH / f"_v_{key}.py"
        path.write_text(make(market, hi))
        res = run_backtest(path, {
            "start_date": "2023-11-01",
            "end_date": "2026-03-15",
            "initial_capital": 10_000.0,
            "universe": f"{market}-PERP on Hyperliquid",
            "store_path": "data/flint.duckdb",
            "raw_output_dir": str(SCRATCH / f"raw_{key}"),
            "include_funding": True,
        })
        results[key] = {k: res.get(k) for k in (
            "oos_sharpe", "oos_sharpe_gross", "is_sharpe", "trades_count",
            "max_drawdown_pct", "turnover_annualized", "total_return_pct",
            "deployment_fraction")}
        print(key, json.dumps(results[key]))
    (SCRATCH / "screen_results.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
