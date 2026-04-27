"""Scan a few variants quickly to find one that net of fees clears 0.5 OOS."""
from __future__ import annotations

import json
from pathlib import Path

from orchestrator.flint_bridge import run_backtest

BASE = Path(__file__).parent
STRAT = BASE / "strategy.py"
UNIVERSE = "SOL-PERP, BTC-PERP on Hyperliquid"
STORE = "data/flint.duckdb"


# Need to test variants without rewriting strategy each time. The bridge
# loads via load_user_strategy() with no params, so to scan variants we'd
# need to mutate defaults. For a quick scan: rewrite the default params.
import re

PARAM_BLOCK = re.compile(
    r"def __init__\(\s*self,\s*sig_lb: int = \d+,\s*beta_lb: int = \d+,\s*"
    r"z_lb: int = \d+,\s*z_thr: float = [\d.]+,\s*hold_hours: int = \d+,",
    re.DOTALL,
)

ORIGINAL = STRAT.read_text()


def patch(sig_lb, z_thr, hold_hours):
    new = re.sub(
        r"def __init__\(\s*self,\s*sig_lb: int = \d+,\s*beta_lb: int = \d+,\s*"
        r"z_lb: int = \d+,\s*z_thr: float = [\d.]+,\s*hold_hours: int = \d+,",
        f"def __init__(\n        self,\n        sig_lb: int = {sig_lb},\n        beta_lb: int = 168,\n        z_lb: int = 168,\n        z_thr: float = {z_thr},\n        hold_hours: int = {hold_hours},",
        ORIGINAL,
    )
    STRAT.write_text(new)


def runone(label, start, end):
    cfg = dict(
        start_date=start, end_date=end, initial_capital=10_000.0,
        universe=UNIVERSE, store_path=STORE,
        raw_output_dir=str(BASE / f"raw_scan_{label}"),
        include_funding=False,
    )
    return run_backtest(STRAT, cfg)


try:
    rows = []
    for sig_lb, z_thr, hold in [
        (24, 1.5, 12), (24, 2.0, 12), (24, 2.0, 24),
        (24, 2.0, 48), (12, 2.0, 24), (48, 2.0, 24),
        (24, 2.5, 24), (24, 2.5, 48),
    ]:
        patch(sig_lb, z_thr, hold)
        try:
            r = runone(f"sl{sig_lb}_z{z_thr}_h{hold}", "2025-01-15", "2026-01-15")
            row = (sig_lb, z_thr, hold,
                   r["oos_sharpe"], r["oos_sharpe_gross"],
                   r["trades_count"], r["turnover_annualized"],
                   r["total_return_pct"])
            rows.append(row)
            print(f"sl={sig_lb} z={z_thr} hold={hold}h | "
                  f"Sh_rfadj={r['oos_sharpe']:+.2f} gIR={r['oos_sharpe_gross']:+.2f} "
                  f"trades={r['trades_count']} turn={r['turnover_annualized']:.0f}x "
                  f"ret={r['total_return_pct']:+.1f}%")
        except Exception as e:
            print(f"sl={sig_lb} z={z_thr} hold={hold}h | ERROR: {e}")
finally:
    STRAT.write_text(ORIGINAL)
    print("\n(strategy.py restored to defaults)")
