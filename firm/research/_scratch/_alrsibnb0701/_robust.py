from pathlib import Path
from orchestrator.flint_bridge import run_backtest
tmpl=Path("firm/signals/sig_injrndrv0701/strategy.py").read_text()
base=tmpl.replace('PRIMARY = "INJ-PERP"','PRIMARY = "INJ-PERP"').replace('HEDGE = "RENDER-PERP"','HEDGE = "SEI-PERP"')
def cfg(a,b): return {"start_date":a,"end_date":b,"initial_capital":10000.0,
    "universe":"INJ-PERP, SEI-PERP on Hyperliquid","store_path":"data/flint.duckdb",
    "raw_output_dir":"firm/research/_scratch/_alrsibnb0701/raw","include_funding":True}
def run(code):
    p=Path("firm/research/_scratch/_alrsibnb0701/_rb.py");p.write_text(code)
    r=run_backtest(p,cfg("2023-11-01","2026-04-01"))
    return round(r["oos_sharpe"],3),round(r["oos_sharpe_gross"],3),r["trades_count"]
print("primary w168/zin2.0/gf0.18", run(base))
print("gross_frac 0.12", run(base.replace("gross_frac: float = 0.18","gross_frac: float = 0.12")))
print("z_in 2.5", run(base.replace("z_in: float = 2.0","z_in: float = 2.5")))
print("window 336", run(base.replace("window: int = 168","window: int = 336")))
