from pathlib import Path
from orchestrator.flint_bridge import run_backtest
import json
base=dict(start_date="2023-11-01", end_date="2026-03-10", initial_capital=10_000.0,
          universe="BNB-PERP on Hyperliquid", store_path="data/flint.duckdb",
          raw_output_dir="firm/research/_scratch/_bnbmidwk/raw", include_funding=True)
sp=Path("firm/research/_scratch/_bnbmidwk/strategy.py")
r=run_backtest(sp, base)
print("ALL KEYS:", sorted(r.keys()))
for k,v in r.items():
    if not isinstance(v,(list,dict)): print(k,"=",v)
