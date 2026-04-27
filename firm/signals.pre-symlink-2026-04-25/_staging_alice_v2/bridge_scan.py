"""Direct bridge scan of vol-gated SOL momentum variants.

Mutates the strategy.py default params, runs IS+OOS via the bridge,
restores strategy.py, prints a table.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from orchestrator.flint_bridge import run_backtest

BASE = Path(__file__).parent
STRAT = BASE / "strategy.py"
UNIVERSE = "SOL-PERP, BTC-PERP on Hyperliquid"
STORE = "data/flint.duckdb"

ORIG = STRAT.read_text()


def patch(sol_thr: float, vol_max: float, hold: int, pf: float) -> None:
    s = ORIG
    s = re.sub(r"sol_thr: float = [\d.]+,", f"sol_thr: float = {sol_thr},", s, count=1)
    s = re.sub(r"vol_max_z: float = [-\d.]+,", f"vol_max_z: float = {vol_max},", s, count=1)
    s = re.sub(r"hold_hours: int = \d+,", f"hold_hours: int = {hold},", s, count=1)
    s = re.sub(r"position_fraction: float = [\d.]+,", f"position_fraction: float = {pf},", s, count=1)
    STRAT.write_text(s)


def runone(label: str, start: str, end: str) -> dict:
    return run_backtest(STRAT, dict(
        start_date=start, end_date=end, initial_capital=10_000.0,
        universe=UNIVERSE, store_path=STORE,
        raw_output_dir=str(BASE / f"raw_bs_{label}"),
        include_funding=False,
    ))


try:
    print(f"{'config':<50}{'IS_Sh':>7}{'IS_grIR':>9}{'IS_n':>5}{'IS_R':>7}{'OOS_Sh':>8}{'OOS_grIR':>10}{'OOS_n':>6}{'OOS_R':>7}")
    grid = []
    for sol_thr in [1.5, 2.0]:
        for vol_max in [-0.5, 0.0, 0.5, 1.0]:
            for hold in [24, 48, 72]:
                for pf in [0.5]:
                    grid.append((sol_thr, vol_max, hold, pf))
    for sol_thr, vol_max, hold, pf in grid:
        patch(sol_thr, vol_max, hold, pf)
        try:
            r_is = runone(f"is_{sol_thr}_{vol_max}_{hold}_{pf}",
                          "2023-11-01", "2025-01-15")
            r_oos = runone(f"oos_{sol_thr}_{vol_max}_{hold}_{pf}",
                           "2025-01-15", "2026-01-15")
            tag = f"thr{sol_thr}_v{vol_max}_h{hold}_pf{pf}"
            print(f"{tag:<50}{r_is['oos_sharpe']:+7.2f}{r_is['oos_sharpe_gross']:+9.2f}"
                  f"{r_is['trades_count']:>5}{r_is['total_return_pct']:+7.1f}"
                  f"{r_oos['oos_sharpe']:+8.2f}{r_oos['oos_sharpe_gross']:+10.2f}"
                  f"{r_oos['trades_count']:>6}{r_oos['total_return_pct']:+7.1f}")
        except Exception as e:
            print(f"  ERR: {tag}: {e}")
finally:
    STRAT.write_text(ORIG)
    print("\n(strategy.py restored to defaults)")
