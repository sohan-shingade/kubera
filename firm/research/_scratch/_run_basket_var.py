from pathlib import Path
from orchestrator.flint_bridge import run_backtest
import importlib.util, json, sys

L=int(sys.argv[1]); V=int(sys.argv[2])
# build a temp strategy file with patched defaults
src=open("firm/research/_scratch/basketvstsmom_strategy.py").read()
src=src.replace("lookback: int = 336","lookback: int = %d"%L).replace("vol_window: int = 168","vol_window: int = %d"%V)
p=Path("firm/research/_scratch/_basket_tmp.py"); p.write_text(src)
res=run_backtest(p,{
 "start_date":"2023-11-01","end_date":"2026-03-15","initial_capital":10000.0,
 "universe":"BTC-PERP, ETH-PERP, SOL-PERP on Hyperliquid","store_path":"data/flint.duckdb",
 "raw_output_dir":"firm/research/_scratch/raw_bv","include_funding":False,
})
print("L%d V%d ->"%(L,V), json.dumps({k:res.get(k) for k in("oos_sharpe","trades_count","turnover_annualized")},default=str))
