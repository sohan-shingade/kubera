"""IS screen for BtcSemivarRegime — 6 pre-registered variants.

Window: 2023-11-01 -> 2024-10-28 ONLY (per prereg). One bridge run per variant.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from orchestrator.flint_bridge import run_backtest

SCRATCH = Path(__file__).resolve().parent
BASE = (SCRATCH / "so_btcsemivar_strategy.py").read_text()

VARIANTS = {
    "v1": dict(window=168, hi=0.60, lo=0.40, mode="level", smooth_hours=0, long_only=False),
    "v2": dict(window=336, hi=0.60, lo=0.40, mode="level", smooth_hours=0, long_only=False),
    "v3": dict(window=168, hi=0.60, lo=0.40, mode="z", smooth_hours=0, long_only=False),
    "v4": dict(window=168, hi=0.55, lo=0.45, mode="level", smooth_hours=0, long_only=False),
    "v5": dict(window=336, hi=0.60, lo=0.40, mode="alwaysin", smooth_hours=24, long_only=False),
    "v6": dict(window=336, hi=0.60, lo=0.40, mode="level", smooth_hours=0, long_only=True),
}


def make_variant(src: str, p: dict) -> str:
    src = re.sub(r"window: int = 168", f"window: int = {p['window']}", src)
    src = re.sub(r"hi: float = 0\.60", f"hi: float = {p['hi']}", src)
    src = re.sub(r"lo: float = 0\.40", f"lo: float = {p['lo']}", src)
    src = re.sub(r'mode: str = "level"', f'mode: str = "{p["mode"]}"', src)
    src = re.sub(r"smooth_hours: int = 0", f"smooth_hours: int = {p['smooth_hours']}", src)
    src = re.sub(r"long_only: bool = False", f"long_only: bool = {p['long_only']}", src)
    return src


def main():
    only = sys.argv[1:] or list(VARIANTS)
    results = {}
    for v in only:
        p = VARIANTS[v]
        path = SCRATCH / f"so_btcsemivar_{v}.py"
        path.write_text(make_variant(BASE, p))
        res = run_backtest(path, {
            "start_date": "2023-11-01",
            "end_date": "2024-10-28",
            "initial_capital": 10_000.0,
            "universe": "BTC-PERP on Hyperliquid",
            "store_path": "data/flint.duckdb",
            "raw_output_dir": str(SCRATCH / "so_btcsemivar_raw"),
            "include_funding": True,
        })
        results[v] = {k: res.get(k) for k in (
            "oos_sharpe", "oos_sharpe_gross", "trades_count",
            "max_drawdown_pct", "turnover_annualized", "total_return_pct")}
        print(v, p)
        print("  ", json.dumps(results[v]))
    (SCRATCH / "so_btcsemivar_is.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
