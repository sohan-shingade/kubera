from pathlib import Path
import json, itertools
from orchestrator.flint_bridge import run_backtest

base = Path("firm/research/_scratch/btcfndz/strategy.py")
src = base.read_text()

cfg = {
    "start_date": "2023-11-01",
    "end_date": "2026-05-29",
    "initial_capital": 10_000.0,
    "universe": "BTC-PERP on Hyperliquid",
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/research/_scratch/btcfndz/raw",
    "include_funding": True,
}

results = []
for w, ez in itertools.product([168, 336, 720], [1.5, 2.0]):
    # patch defaults
    patched = src.replace("window_h: int = 336,", f"window_h: int = {w},")
    patched = patched.replace("enter_z: float = 1.5,", f"enter_z: float = {ez},")
    p = Path(f"firm/research/_scratch/btcfndz/_v_{w}_{ez}.py")
    p.write_text(patched)
    try:
        r = run_backtest(p, cfg)
        row = dict(w=w, ez=ez, oos=r.get("oos_sharpe"), is_=r.get("is_sharpe"),
                   sharpe=r.get("sharpe"), trades=r.get("trades_count"),
                   ret=r.get("total_return"))
    except Exception as e:
        row = dict(w=w, ez=ez, error=str(e)[:160])
    print(row)
    results.append(row)

Path("firm/research/_scratch/btcfndz/_grid_out.json").write_text(json.dumps(results, indent=2))
