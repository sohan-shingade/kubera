"""Pre-registered carry sweep: window {7d,14d} x direction {fade,follow}, K=3. IS pick -> OOS."""
import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

HERE = Path("firm/research/_scratch/_altcarry")
BASE = (HERE / "strategy.py").read_text()
UNIVERSE = ("ARB-PERP, AVAX-PERP, BNB-PERP, BONK-PERP, DOGE-PERP, INJ-PERP, JUP-PERP, "
            "LINK-PERP, OP-PERP, PYTH-PERP, RENDER-PERP, SEI-PERP, SUI-PERP, TIA-PERP, "
            "WIF-PERP, XRP-PERP on Hyperliquid")
STORE = "data/flint.duckdb"
IS = {"start_date": "2023-12-01", "end_date": "2024-12-31"}
OOS = {"start_date": "2025-01-01", "end_date": "2026-03-15"}

def variant(window, follow):
    code = re.sub(r"fund_window_days: int = \d+", f"fund_window_days: int = {window}", BASE)
    code = re.sub(r"follow: int = \d+", f"follow: int = {follow}", code)
    p = HERE / f"_v_w{window}_f{follow}.py"; p.write_text(code); return p

def cfg(w, raw):
    return {**w, "initial_capital": 10_000.0, "universe": UNIVERSE, "store_path": STORE,
            "resolution_s": 3600, "raw_output_dir": str(HERE / raw), "include_funding": True}

results = []
for window in (7, 14):
    for follow in (0, 1):
        p = variant(window, follow)
        try:
            r = run_backtest(p, cfg(IS, "raw_is"))
            results.append((window, follow, r["oos_sharpe"], r["oos_sharpe_gross"],
                            r["trades_count"], r["max_drawdown_pct"], r["turnover_annualized"]))
            print(f"IS w={window} follow={follow}: net={r['oos_sharpe']:.3f} "
                  f"gross={r['oos_sharpe_gross']:.3f} tr={r['trades_count']} "
                  f"dd={r['max_drawdown_pct']:.1f} turn={r['turnover_annualized']:.1f}")
        except Exception as e:
            print(f"IS w={window} follow={follow}: ERROR {e}")

if results:
    best = max(results, key=lambda x: x[2])
    print(f"\nIS-best: w={best[0]} follow={best[1]} (IS net {best[2]:.3f})")
    bp = variant(best[0], best[1])
    oos = run_backtest(bp, cfg(OOS, "raw"))
    print(f"\n=== OOS (IS-best) ===")
    for k in ("oos_sharpe","oos_sharpe_gross","trades_count","max_drawdown_pct",
              "turnover_annualized","total_return_pct"):
        print(f"  {k}: {oos[k]}")
    (HERE / "prelim_backtest.json").write_text(json.dumps(oos, indent=2, default=str))
    (HERE / "is_best.json").write_text(json.dumps(
        {"window": best[0], "follow": best[1], "is_net": best[2],
         "all_is": [{"w":r[0],"follow":r[1],"net":r[2],"gross":r[3],"tr":r[4],"dd":r[5],"turn":r[6]} for r in results]},
        indent=2))
    print("\nwrote prelim_backtest.json + is_best.json")
