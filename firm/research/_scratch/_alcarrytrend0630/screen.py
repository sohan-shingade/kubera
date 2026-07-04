from pathlib import Path
from orchestrator.flint_bridge import run_backtest
SP = Path("firm/research/_scratch/_alcarrytrend0630/strategy.py")
BASE = dict(initial_capital=10_000.0, store_path="data/flint.duckdb",
            raw_output_dir="firm/research/_scratch/_alcarrytrend0630/raw",
            include_funding=True, funding_venue="hyperliquid")
WINS = {"full":("2023-11-01","2026-03-31"),"IS":("2023-11-01","2025-01-15"),"OOS":("2025-01-16","2026-03-31")}
for m in ["ARB-PERP","AVAX-PERP","LINK-PERP","DOGE-PERP"]:
    print(f"\n=== {m} ===")
    for w,(a,b) in WINS.items():
        try:
            r=run_backtest(SP,{**BASE,"universe":f"{m} on Hyperliquid","start_date":a,"end_date":b})
            print(f"  {w:4} rf={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trd={r['trades_count']} turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f}")
        except Exception as e:
            print(f"  {w:4} ERR {type(e).__name__}: {str(e)[:70]}")
