import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

# sanity: weekday mapping. 2026-06-13 is a Saturday.
import datetime as dt
ts = int(dt.datetime(2026, 6, 13, tzinfo=dt.timezone.utc).timestamp())
wd = (ts // 86400 + 3) % 7
print("weekday check 2026-06-13:", wd, "(expect 5=Sat)")

UNI = ("11-name alt perp basket: ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, "
       "INJ-PERP, LINK-PERP, OP-PERP, SEI-PERP, SUI-PERP, TIA-PERP, XRP-PERP; "
       "Pyth-priced, weekend calendar long/short, executed on Hyperliquid")

cfg = {
    "start_date": "2023-11-01",
    "end_date": "2026-03-13",
    "initial_capital": 10_000.0,
    "universe": UNI,
    "store_path": "data/flint.duckdb",
    "raw_output_dir": "firm/research/_scratch/_altwkend/raw",
    "include_funding": True,
}
res = run_backtest(Path("firm/research/_scratch/_altwkend/strategy.py"), cfg)
print("oos_sharpe:", res.get("oos_sharpe"))
print("oos_sharpe_gross:", res.get("oos_sharpe_gross"))
print("walk_forward:", res.get("walk_forward_sharpe"))
print("trades:", res.get("trades_count"))
print("turnover:", res.get("turnover_annualized"))
print("maxdd%:", res.get("max_drawdown_pct"))
print("total_return%:", res.get("total_return_pct"))
Path("firm/research/_scratch/_altwkend/prelim_backtest.json").write_text(json.dumps(res, indent=2))
