"""IS sweep over the 6 pre-registered variants, then OOS on the IS-best.

Variants: z_entry in {1.5,2.0,2.5} x base_window_d in {20,30}. Fixed lag=2d,
z_exit=0.5, hold_max=10d, leg=45%. Daily candles, no funding (dollar-neutral pair).
"""
import json
import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

HERE = Path("firm/research/_scratch/_ethbtcd")
BASE = (HERE / "strategy.py").read_text()
UNIVERSE = "ETH-PERP, BTC-PERP on Hyperliquid"
STORE = "data/flint.duckdb"

IS = {"start_date": "2023-12-01", "end_date": "2024-12-31"}
OOS = {"start_date": "2025-01-01", "end_date": "2026-03-15"}


def make_variant(z_entry, window):
    code = re.sub(r"base_window_d: int = \d+", f"base_window_d: int = {window}", BASE)
    code = re.sub(r"z_entry: float = [\d.]+", f"z_entry: float = {z_entry}", code)
    p = HERE / f"_v_z{z_entry}_w{window}.py"
    p.write_text(code)
    return p


def cfg(window_dict, raw):
    return {
        **window_dict,
        "initial_capital": 10_000.0,
        "universe": UNIVERSE,
        "store_path": STORE,
        "resolution_s": 86400,
        "raw_output_dir": str(HERE / raw),
        "include_funding": False,
    }


variants = [(ze, w) for ze in (1.5, 2.0, 2.5) for w in (20, 30)]
results = []
for ze, w in variants:
    p = make_variant(ze, w)
    try:
        r = run_backtest(p, cfg(IS, "raw_is"))
        results.append((ze, w, r["oos_sharpe"], r["oos_sharpe_gross"], r["trades_count"],
                        r["max_drawdown_pct"], r["turnover_annualized"]))
        print(f"IS z={ze} w={w}: net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} "
              f"trades={r['trades_count']} dd={r['max_drawdown_pct']:.1f} turn={r['turnover_annualized']:.0f}")
    except Exception as e:
        print(f"IS z={ze} w={w}: ERROR {e}")

# Pick IS-best by net Sharpe.
best = max(results, key=lambda x: x[2])
print(f"\nIS-best: z={best[0]} w={best[1]} (IS net {best[2]:.3f})")

# OOS on IS-best, this becomes prelim.
bp = make_variant(best[0], best[1])
oos = run_backtest(bp, cfg(OOS, "raw"))
print(f"\n=== OOS (IS-best z={best[0]} w={best[1]}) ===")
print(f"  net  Sharpe : {oos['oos_sharpe']:.4f}")
print(f"  gross Sharpe: {oos['oos_sharpe_gross']:.4f}")
print(f"  trades      : {oos['trades_count']}")
print(f"  max_dd_pct  : {oos['max_drawdown_pct']:.2f}")
print(f"  turnover    : {oos['turnover_annualized']:.1f}")
print(f"  total_ret   : {oos['total_return_pct']:.2f}")
(HERE / "is_best.json").write_text(json.dumps(
    {"z_entry": best[0], "base_window_d": best[1], "is_net": best[2],
     "all_is": [{"z": r[0], "w": r[1], "net": r[2], "gross": r[3], "trades": r[4],
                 "dd": r[5], "turn": r[6]} for r in results]}, indent=2))
(HERE / "prelim_backtest.json").write_text(json.dumps(oos, indent=2, default=str))
print("\nwrote is_best.json + prelim_backtest.json")
