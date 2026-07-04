from pathlib import Path
import json
from orchestrator.flint_bridge import run_backtest
p=Path("firm/research/_scratch/_bnbmidwk/strategy.py")
cfg=dict(start_date="2023-11-01", end_date="2026-03-10", initial_capital=10_000.0,
         universe="BNB-PERP on Hyperliquid", store_path="data/flint.duckdb",
         raw_output_dir="firm/research/_scratch/_bnbmidwk/raw", include_funding=True)
res=[]
for i in range(3):
    r=run_backtest(p, cfg)
    res.append(round(r['oos_sharpe'],6))
    if i==0: full=r
print("3 runs oos_sharpe:", res)
print("dd",round(full['max_drawdown_pct'],2),"turn",round(full['turnover_annualized'],1),
      "tr",full['trades_count'],"ret",round(full['total_return_pct'],2),"gross",round(full['oos_sharpe_gross'],3))
Path("firm/research/_scratch/_bnbmidwk/prelim_backtest.json").write_text(json.dumps(full,indent=2,default=str))
print("saved prelim")
