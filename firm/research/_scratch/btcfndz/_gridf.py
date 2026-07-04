from pathlib import Path
import itertools
from orchestrator.flint_bridge import run_backtest
base = Path("firm/research/_scratch/btcfndz/strategy_follow.py")
src = base.read_text()
cfg = {"start_date":"2023-11-01","end_date":"2026-05-29","initial_capital":10000.0,
       "universe":"BTC-PERP on Hyperliquid","store_path":"data/flint.duckdb",
       "raw_output_dir":"firm/research/_scratch/btcfndz/raw","include_funding":True}
for w, ez in itertools.product([168,336,720],[1.5,2.0]):
    patched = src.replace("window_h: int = 336,", f"window_h: int = {w},").replace("enter_z: float = 1.5,", f"enter_z: float = {ez},")
    p = Path(f"firm/research/_scratch/btcfndz/_ff_{w}_{ez}.py"); p.write_text(patched)
    try:
        r = run_backtest(p, cfg)
        print(dict(w=w,ez=ez,oos=round(r.get("oos_sharpe") or 0,3),trades=r.get("trades_count"),ret=r.get("total_return")))
    except Exception as e:
        print(dict(w=w,ez=ez,error=str(e)[:120]))
