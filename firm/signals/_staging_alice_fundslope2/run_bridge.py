"""Run the strategy through orchestrator.flint_bridge.run_backtest on
the IS window first, then the OOS window.

NOTE: The data store currently holds only 2025-10-27 -> 2026-04-26 of
hourly candles + HL funding for BTC/ETH. We honor the > 90-day OOS-end
constraint (today=2026-04-26 -> OOS end <= 2026-01-26).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from orchestrator.flint_bridge import run_backtest


HERE = Path(__file__).resolve().parent
STRATEGY = HERE / "strategy.py"
STORE = REPO / "data" / "flint.duckdb"

# Pre-registered (data-availability-driven):
IS_START = "2025-10-28"
IS_END = "2025-12-15"
OOS_START = "2025-12-16"
OOS_END = "2026-01-26"
FULL_START = "2025-10-28"
FULL_END = "2026-01-26"

# Variant grid (REVERSION direction, per-hour funding-rate units):
THRESHOLD_GRID = [2.0e-6, 3.0e-6, 5.0e-6, 7.0e-6, 1.0e-5]


def _patch_threshold(threshold: float) -> Path:
    src = STRATEGY.read_text()
    needle = "threshold: float = 3.0e-6,"
    if needle not in src:
        raise RuntimeError("threshold default needle not found in strategy.py")
    rep = f"threshold: float = {threshold:.1e},"
    patched = src.replace(needle, rep)
    out = HERE / f"strategy_thr_{threshold:.1e}.py"
    out.write_text(patched)
    return out


def _run(start: str, end: str, raw_subdir: str, strategy_path: Path = STRATEGY) -> dict:
    raw_dir = HERE / raw_subdir
    raw_dir.mkdir(parents=True, exist_ok=True)
    cfg = {
        "start_date": start,
        "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "BTC-PERP on Hyperliquid",
        "store_path": str(STORE),
        "raw_output_dir": str(raw_dir),
        "include_funding": True,
        "fee_rate": 0.0005,
        "risk_free_rate_annual": 0.05,
    }
    return run_backtest(strategy_path, cfg)


def _print(label, res):
    print(f"{label} Sharpe={res['oos_sharpe']:+.4f} (gross IR={res['oos_sharpe_gross']:+.4f}) "
          f"trades={res['trades_count']} turnover={res['turnover_annualized']:.1f}/yr "
          f"return={res['total_return_pct']:+.2f}% MDD={res['max_drawdown_pct']:+.2f}%")


def cmd_is() -> None:
    res = _run(IS_START, IS_END, "raw_is")
    (HERE / "is_backtest.json").write_text(json.dumps(res, indent=2, default=str))
    _print("IS  ", res)


def cmd_oos() -> None:
    res = _run(OOS_START, OOS_END, "raw_oos")
    (HERE / "oos_backtest.json").write_text(json.dumps(res, indent=2, default=str))
    _print("OOS ", res)


def cmd_full() -> None:
    res = _run(FULL_START, FULL_END, "raw_full")
    (HERE / "full_backtest.json").write_text(json.dumps(res, indent=2, default=str))
    _print("FULL", res)


def cmd_sweep() -> None:
    rows = []
    for thr in THRESHOLD_GRID:
        sp = _patch_threshold(thr)
        try:
            res = _run(IS_START, IS_END, f"raw_is_thr_{thr:.1e}", strategy_path=sp)
            rows.append({"threshold": thr, "is_sharpe": res["oos_sharpe"],
                         "is_gross_ir": res["oos_sharpe_gross"],
                         "trades": res["trades_count"],
                         "turnover": res["turnover_annualized"],
                         "ret_pct": res["total_return_pct"],
                         "mdd_pct": res["max_drawdown_pct"]})
            print(f"thr={thr:.1e}: IS Sharpe={res['oos_sharpe']:+.4f} "
                  f"(IR={res['oos_sharpe_gross']:+.4f}) trades={res['trades_count']} "
                  f"turnover={res['turnover_annualized']:.1f}/yr "
                  f"ret={res['total_return_pct']:+.2f}% MDD={res['max_drawdown_pct']:+.2f}%")
        except Exception as e:
            print(f"thr={thr:.1e}: ERROR {e}")
            rows.append({"threshold": thr, "error": str(e)})
    (HERE / "sweep_is.json").write_text(json.dumps(rows, indent=2, default=str))


def cmd_sweep_oos() -> None:
    rows = []
    for thr in THRESHOLD_GRID:
        sp = HERE / f"strategy_thr_{thr:.1e}.py"
        if not sp.exists():
            sp = _patch_threshold(thr)
        try:
            res = _run(OOS_START, OOS_END, f"raw_oos_thr_{thr:.1e}", strategy_path=sp)
            rows.append({"threshold": thr, "oos_sharpe": res["oos_sharpe"],
                         "oos_gross_ir": res["oos_sharpe_gross"],
                         "trades": res["trades_count"],
                         "turnover": res["turnover_annualized"],
                         "ret_pct": res["total_return_pct"],
                         "mdd_pct": res["max_drawdown_pct"]})
            print(f"thr={thr:.1e}: OOS Sharpe={res['oos_sharpe']:+.4f} "
                  f"(IR={res['oos_sharpe_gross']:+.4f}) trades={res['trades_count']} "
                  f"turnover={res['turnover_annualized']:.1f}/yr "
                  f"ret={res['total_return_pct']:+.2f}% MDD={res['max_drawdown_pct']:+.2f}%")
        except Exception as e:
            print(f"thr={thr:.1e}: ERROR {e}")
            rows.append({"threshold": thr, "error": str(e)})
    (HERE / "sweep_oos.json").write_text(json.dumps(rows, indent=2, default=str))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "is"
    {"is": cmd_is, "oos": cmd_oos, "full": cmd_full,
     "sweep": cmd_sweep, "sweep_oos": cmd_sweep_oos}[cmd]()
