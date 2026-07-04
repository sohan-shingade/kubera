import json, itertools, importlib, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

STRAT = Path("firm/signals/_scratch/_injrev0623/strategy.py")
src = STRAT.read_text()

def patched(k, rb, tv):
    s = src.replace("lookback_h: int = 12", f"lookback_h: int = {k}")
    s = s.replace("rebalance_h: int = 12", f"rebalance_h: int = {rb}")
    s = s.replace("target_daily_vol: float = 0.012", f"target_daily_vol: float = {tv}")
    p = Path(f"firm/signals/_scratch/_injrev0623/_v_{k}_{rb}_{int(tv*1000)}.py")
    p.write_text(s)
    return p

def bt(p, start, end):
    return run_backtest(p, {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "INJ-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": "firm/signals/_scratch/_injrev0623/raw",
        "include_funding": True,
    })

# pre-registered variant grid (<=10): K x rebalance x 2 vol levels
grid = [(6,6,0.012),(12,12,0.012),(24,12,0.012),(12,6,0.012),(12,12,0.018),(24,24,0.012)]
print("=== FULL WINDOW 2023-11-01 -> 2026-03-15 ===")
results=[]
for k,rb,tv in grid:
    p = patched(k,rb,tv)
    try:
        r = bt(p, "2023-11-01","2026-03-15")
        print(f"K{k} rb{rb} tv{tv}: oos_sharpe={r['oos_sharpe']:+.3f} gross={r['oos_sharpe_gross']:+.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} ret%={r['total_return_pct']:+.1f} dd%={r['max_drawdown_pct']:.1f}")
        results.append((k,rb,tv,r))
    except Exception as e:
        print(f"K{k} rb{rb} tv{tv}: ERROR {e}")

# holdout split check on best by full-window sharpe
if results:
    best = max(results, key=lambda x: x[3]['oos_sharpe'])
    k,rb,tv,_ = best
    print(f"\n=== HOLDOUT CHECK best=K{k} rb{rb} tv{tv} ===")
    p = patched(k,rb,tv)
    for lbl,s,e in [("IS 23-11->25-03","2023-11-01","2025-03-01"),("OOS 25-03->26-03","2025-03-01","2026-03-15")]:
        try:
            r=bt(p,s,e)
            print(f"{lbl}: oos_sharpe={r['oos_sharpe']:+.3f} trades={r['trades_count']} ret%={r['total_return_pct']:+.1f}")
        except Exception as ex:
            print(f"{lbl}: ERROR {ex}")
