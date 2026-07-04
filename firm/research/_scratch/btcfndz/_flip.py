from pathlib import Path
import json, itertools
from orchestrator.flint_bridge import run_backtest

base = Path("firm/research/_scratch/btcfndz/strategy.py")
src = base.read_text()
# FLIP: follow funding instead of fade. Swap SHORT/LONG in the entry block.
src = src.replace("target_side: Optional[Side] = Side.SHORT", "target_side: Optional[Side] = Side.__FOLLOWHI__")
src = src.replace("target_side = Side.LONG", "target_side = Side.__FOLLOWLO__")
# in held-flip logic too: held side semantics differ; simplest = just test entries, ignore hysteresis flip correctness for screen
src = src.replace("Side.__FOLLOWHI__", "Side.LONG").replace("Side.__FOLLOWLO__", "Side.SHORT")

cfg = {"start_date":"2023-11-01","end_date":"2026-05-29","initial_capital":10000.0,
       "universe":"BTC-PERP on Hyperliquid","store_path":"data/flint.duckdb",
       "raw_output_dir":"firm/research/_scratch/btcfndz/raw","include_funding":True}

for w, ez in itertools.product([168,336,720],[1.5,2.0]):
    patched = src.replace("window_h: int = 336,", f"window_h: int = {w},").replace("enter_z: float = 1.5,", f"enter_z: float = {ez},")
    p = Path(f"firm/research/_scratch/btcfndz/_f_{w}_{ez}.py")
    p.write_text(patched)
    try:
        r = run_backtest(p, cfg)
        print(dict(w=w,ez=ez,oos=r.get("oos_sharpe"),trades=r.get("trades_count")))
    except Exception as e:
        print(dict(w=w,ez=ez,error=str(e)[:120]))
