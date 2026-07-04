import json, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_alfundslp0626")

def bt(stratfile, market, start, end):
    cfg = {
        "start_date": start, "end_date": end, "initial_capital": 10_000.0,
        "universe": f"{market} on Hyperliquid", "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"), "include_funding": True,
    }
    r = run_backtest(BASE / stratfile, cfg)
    return r

def fmt(r):
    return f"oos_sharpe(rf)={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} dd={r.get('max_drawdown_pct')}"

if __name__ == "__main__":
    market = sys.argv[1] if len(sys.argv) > 1 else "LINK-PERP"
    # full window (respect 90d rule: end <= 2026-03-28)
    full = bt("strat_slopefade.py", market, "2023-11-01", "2026-03-28")
    h1   = bt("strat_slopefade.py", market, "2023-11-01", "2025-01-15")
    h2   = bt("strat_slopefade.py", market, "2025-01-15", "2026-03-28")
    oos  = bt("strat_slopefade.py", market, "2026-03-28", "2026-06-10")  # true held-out
    print(f"=== {market} FundingSlopeFade ===")
    print("FULL ", fmt(full))
    print("H1   ", fmt(h1))
    print("H2   ", fmt(h2))
    print("HELD ", fmt(oos))
    # NOTE: strat market param is hardcoded default LINK-PERP; edit default to match.
