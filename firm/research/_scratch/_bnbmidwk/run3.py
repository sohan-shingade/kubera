from pathlib import Path
import importlib.util, json
from orchestrator.flint_bridge import run_backtest
# Generate variant strategy files by overriding defaults in source text
src=Path("firm/research/_scratch/_bnbmidwk/strategy.py").read_text()
variants={
 "tue_wed": ("long_days: tuple = (2,)","long_days: tuple = (2,)").__class__ and [("short_days: tuple = (3,)","short_days: tuple = (1,)")],
 "wed_only":[("short_days: tuple = (3,)","short_days: tuple = ()")],
 "wed_thu_48":[("hold_hours: int = 24","hold_hours: int = 48")],
}
base=dict(start_date="2023-11-01", end_date="2026-03-10", initial_capital=10_000.0,
          universe="BNB-PERP on Hyperliquid", store_path="data/flint.duckdb",
          raw_output_dir="firm/research/_scratch/_bnbmidwk/raw", include_funding=True)
for name,subs in variants.items():
    t=src
    for a,b in subs: t=t.replace(a,b)
    p=Path(f"firm/research/_scratch/_bnbmidwk/var_{name}.py"); p.write_text(t)
    r=run_backtest(p, base)
    print(name, "oos",round(r['oos_sharpe'],3),"gross",round(r['oos_sharpe_gross'],3),
          "tr",r['trades_count'],"turn",round(r['turnover_annualized'],1),"dd",round(r['max_drawdown_pct'],1),"ret",round(r['total_return_pct'],1))
