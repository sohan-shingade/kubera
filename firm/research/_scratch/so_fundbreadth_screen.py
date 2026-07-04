"""IS screen for AltFundingBreadthBtc — 6 pre-registered variants.

Window: 2023-11-01 -> 2024-10-28 ONLY (per prereg). One bridge run per variant.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from orchestrator.flint_bridge import run_backtest

SCRATCH = Path(__file__).resolve().parent
BASE = (SCRATCH / "so_fundbreadth_strategy.py").read_text()

UNIVERSE = ("BTC-PERP, ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, "
            "SUI-PERP, TIA-PERP, WIF-PERP, XRP-PERP on Hyperliquid")

VARIANTS = {
    "v1": dict(mode="sign", smooth_hours=168, threshold=0.5, long_only=False),
    "v2": dict(mode="sign", smooth_hours=168, threshold=0.25, long_only=False),
    "v3": dict(mode="z", smooth_hours=24, threshold=1.0, long_only=False),
    "v4": dict(mode="z", smooth_hours=24, threshold=1.5, long_only=False),
    "v5": dict(mode="alwaysin", smooth_hours=168, threshold=0.5, long_only=False),
    "v6": dict(mode="sign", smooth_hours=168, threshold=0.5, long_only=True),
}


def make_variant(src: str, p: dict) -> str:
    src = re.sub(r'mode: str = "sign"', f'mode: str = "{p["mode"]}"', src)
    src = re.sub(r"smooth_hours: int = 168", f"smooth_hours: int = {p['smooth_hours']}", src)
    src = re.sub(r"threshold: float = 0\.5", f"threshold: float = {p['threshold']}", src)
    src = re.sub(r"long_only: bool = False", f"long_only: bool = {p['long_only']}", src)
    return src


def main():
    only = sys.argv[1:] or list(VARIANTS)
    results = {}
    for v in only:
        p = VARIANTS[v]
        path = SCRATCH / f"so_fundbreadth_{v}.py"
        path.write_text(make_variant(BASE, p))
        res = run_backtest(path, {
            "start_date": "2023-11-01",
            "end_date": "2024-10-28",
            "initial_capital": 10_000.0,
            "universe": UNIVERSE,
            "store_path": "data/flint.duckdb",
            "raw_output_dir": str(SCRATCH / "so_fundbreadth_raw"),
            "include_funding": True,
        })
        results[v] = {k: res.get(k) for k in (
            "oos_sharpe", "oos_sharpe_gross", "trades_count",
            "max_drawdown_pct", "turnover_annualized", "total_return_pct")}
        print(v, p)
        print("  ", json.dumps(results[v]))
    (SCRATCH / "so_fundbreadth_is.json").write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
