from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base=dict(start_date="2023-11-01", end_date="2026-03-10", initial_capital=10_000.0,
          universe="BNB-PERP on Hyperliquid", store_path="data/flint.duckdb",
          raw_output_dir="firm/research/_scratch/_bnbmidwk/raw", include_funding=True)
sp=Path("firm/research/_scratch/_bnbmidwk/strategy.py")
r=run_backtest(sp, base)
keys=["oos_sharpe","is_sharpe","sharpe","trades_count","total_return","max_drawdown","turnover_annualized","deploy_fraction","funding_pnl"]
print({k:r.get(k) for k in keys})
