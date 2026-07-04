import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_alfundslp0626")
UNIV = "LINK-PERP, AVAX-PERP, DOGE-PERP, XRP-PERP on Hyperliquid"

def bt(start, end):
    cfg = {"start_date": start, "end_date": end, "initial_capital": 10_000.0,
           "universe": UNIV, "store_path": "data/flint.duckdb",
           "raw_output_dir": str(BASE / "raw"), "include_funding": True}
    return run_backtest(BASE / "strat_basket.py", cfg)

def fmt(r):
    return (f"oos(rf)={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} "
            f"trades={r['trades_count']} dd={r.get('max_drawdown_pct')} "
            f"vol={r.get('annualized_volatility_pct')}")

if __name__ == "__main__":
    full = bt("2023-11-01", "2026-03-28")
    h1   = bt("2023-11-01", "2025-01-15")
    h2   = bt("2025-01-15", "2026-03-28")
    held = bt("2026-03-28", "2026-06-10")
    print("FULL ", fmt(full))
    print("H1   ", fmt(h1))
    print("H2   ", fmt(h2))
    print("HELD ", fmt(held))
    json.dump(full, open(BASE / "full_result.json", "w"), indent=2, default=str)
