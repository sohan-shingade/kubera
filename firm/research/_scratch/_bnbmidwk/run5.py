from pathlib import Path
from orchestrator.flint_bridge import run_backtest
p=Path("firm/research/_scratch/_bnbmidwk/strategy.py")  # default = Wed-long/Thu-short
def go(s,e,lbl):
    base=dict(start_date=s, end_date=e, initial_capital=10_000.0,
          universe="BNB-PERP on Hyperliquid", store_path="data/flint.duckdb",
          raw_output_dir="firm/research/_scratch/_bnbmidwk/raw", include_funding=True)
    r=run_backtest(p, base)
    print(lbl,"oos",round(r['oos_sharpe'],3),"gross",round(r['oos_sharpe_gross'],3),
          "tr",r['trades_count'],"turn",round(r['turnover_annualized'],1),"dd",round(r['max_drawdown_pct'],1),"ret",round(r['total_return_pct'],1))
go("2023-11-01","2025-01-01","H1")
go("2025-01-01","2026-06-05","H2-recent")
go("2023-11-01","2026-06-05","FULL")
