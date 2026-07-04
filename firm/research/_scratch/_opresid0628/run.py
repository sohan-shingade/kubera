import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

STRAT = Path("firm/research/_scratch/_opresid0628/strategy.py")
UNIV = "OP-PERP, ARB-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, XRP-PERP on Hyperliquid"
base = dict(initial_capital=10_000.0, universe=UNIV,
            store_path="data/flint.duckdb", include_funding=True)

wins = {
    "full": ("2023-11-01", "2026-03-20"),
    "is":   ("2023-11-01", "2025-03-01"),
    "oos":  ("2025-03-01", "2026-03-20"),
}
out = {}
for k,(s,e) in wins.items():
    cfg = dict(base, start_date=s, end_date=e,
               raw_output_dir=f"firm/research/_scratch/_opresid0628/raw_{k}")
    try:
        r = run_backtest(STRAT, cfg)
        out[k] = r
        print(f"{k:4s} net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} "
              f"trades={r['trades_count']} dd={r['max_drawdown_pct']:.1f} "
              f"turn={r['turnover_annualized']:.1f} ret={r['total_return_pct']:.1f}")
    except Exception as ex:
        out[k] = {"error": f"{type(ex).__name__}: {ex}"}
        print(f"{k:4s} ERROR {ex}")
json.dump(out, open("firm/research/_scratch/_opresid0628/results.json","w"), indent=2, default=str)
