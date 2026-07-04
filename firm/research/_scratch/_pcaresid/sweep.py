"""Pre-registered residual-reversion sweep: resid_window {3,5,7}d x K {3,4} = 6. IS pick -> OOS."""
import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

HERE = Path("firm/research/_scratch/_pcaresid")
BASE = (HERE / "strategy.py").read_text()
UNIVERSE = ("ARB-PERP, AVAX-PERP, BNB-PERP, BONK-PERP, DOGE-PERP, INJ-PERP, JUP-PERP, "
            "LINK-PERP, OP-PERP, PYTH-PERP, RENDER-PERP, SEI-PERP, SUI-PERP, TIA-PERP, "
            "WIF-PERP, XRP-PERP on Hyperliquid")
STORE = "data/flint.duckdb"
IS = {"start_date": "2023-12-01", "end_date": "2024-12-31"}
OOS = {"start_date": "2025-01-01", "end_date": "2026-03-15"}

def variant(rw, k):
    code = re.sub(r"resid_window_days: int = \d+", f"resid_window_days: int = {rw}", BASE)
    code = re.sub(r"n_legs: int = \d+", f"n_legs: int = {k}", code)
    p = HERE / f"_v_rw{rw}_k{k}.py"; p.write_text(code); return p

def cfg(w, raw):
    return {**w, "initial_capital": 10_000.0, "universe": UNIVERSE, "store_path": STORE,
            "resolution_s": 3600, "raw_output_dir": str(HERE / raw), "include_funding": True}

results = []
for rw in (3, 5, 7):
    for k in (3, 4):
        p = variant(rw, k)
        try:
            r = run_backtest(p, cfg(IS, "raw_is"))
            results.append((rw, k, r["oos_sharpe"], r["oos_sharpe_gross"],
                            r["trades_count"], r["max_drawdown_pct"], r["turnover_annualized"]))
            print(f"IS rw={rw} K={k}: net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} "
                  f"tr={r['trades_count']} dd={r['max_drawdown_pct']:.1f} turn={r['turnover_annualized']:.1f}")
        except Exception as e:
            print(f"IS rw={rw} K={k}: ERROR {e}")

if results:
    best = max(results, key=lambda x: x[2])
    print(f"\nIS-best: rw={best[0]} K={best[1]} (IS net {best[2]:.3f})")
    bp = variant(best[0], best[1])
    oos = run_backtest(bp, cfg(OOS, "raw"))
    print("\n=== OOS (IS-best) ===")
    for key in ("oos_sharpe","oos_sharpe_gross","trades_count","max_drawdown_pct",
                "turnover_annualized","total_return_pct"):
        print(f"  {key}: {oos[key]}")
    (HERE / "prelim_backtest.json").write_text(json.dumps(oos, indent=2, default=str))
    (HERE / "is_best.json").write_text(json.dumps(
        {"resid_window": best[0], "n_legs": best[1], "is_net": best[2],
         "all_is": [{"rw":r[0],"k":r[1],"net":r[2],"gross":r[3],"tr":r[4],"dd":r[5],"turn":r[6]} for r in results]},
        indent=2))
    print("\nwrote prelim_backtest.json + is_best.json")
