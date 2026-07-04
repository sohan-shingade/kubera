from pathlib import Path
from orchestrator.flint_bridge import run_backtest

SP = Path("firm/research/_scratch/_alhvrev0630/strategy.py")
BASE = dict(initial_capital=10_000.0, store_path="data/flint.duckdb",
            raw_output_dir="firm/research/_scratch/_alhvrev0630/raw", include_funding=False)
WINS = {
    "full": ("2023-11-01", "2026-03-31"),
    "IS":   ("2023-11-01", "2025-01-15"),
    "OOS":  ("2025-01-16", "2026-03-31"),
}
MKTS = ["OP-PERP", "ARB-PERP", "SUI-PERP", "AVAX-PERP"]

for m in MKTS:
    row = {}
    for w,(a,b) in WINS.items():
        try:
            r = run_backtest(SP, {**BASE, "universe": f"{m} on Hyperliquid",
                                  "start_date": a, "end_date": b})
            row[w] = (round(r["oos_sharpe"],3), round(r["oos_sharpe_gross"],3),
                      r["trades_count"], round(r["turnover_annualized"],1),
                      round(r["max_drawdown_pct"],1))
        except Exception as e:
            row[w] = f"ERR {type(e).__name__}: {str(e)[:60]}"
    print(f"\n=== {m} ===")
    for w in WINS:
        print(f"  {w:4} rf/gross/trd/turn/dd = {row[w]}")
