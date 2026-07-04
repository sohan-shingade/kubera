import json, pathlib, re
from orchestrator.flint_bridge import run_backtest

base = pathlib.Path("firm/research/_scratch/_btcfailbreak/strategy.py").read_text()
outdir = pathlib.Path("firm/research/_scratch/_btcfailbreak"); 

def mk(n, hold, lo):
    s = base
    s = re.sub(r"n: int = \d+", f"n: int = {n}", s)
    s = re.sub(r"hold: int = \d+", f"hold: int = {hold}", s)
    s = re.sub(r"long_only: bool = \w+", f"long_only: bool = {lo}", s)
    p = outdir / f"_v_{n}_{hold}_{lo}.py"
    p.write_text(s); return p

variants = [
    ("v1", 72, 24, "False"),
    ("v2", 72, 48, "False"),
    ("v3", 168, 24, "False"),
    ("v4", 168, 48, "False"),
    ("v5", 72, 24, "True"),
    ("v6", 168, 24, "True"),
]
cfg = dict(start_date="2023-11-01", end_date="2024-11-01", initial_capital=10000.0,
           universe="BTC-PERP on Hyperliquid", store_path="data/flint.duckdb",
           raw_output_dir=str(outdir/"raw"), include_funding=False, resolution_s=3600)

print(f"{'var':4} {'n':4} {'h':3} {'lo':5} {'oos':>7} {'gross':>7} {'wf':>7} {'tr':>5} {'turn':>7} {'dd':>7}")
for name,n,h,lo in variants:
    p = mk(n,h,lo)
    try:
        r = run_backtest(p, dict(cfg))
        print(f"{name:4} {n:4} {h:3} {lo:5} {r['oos_sharpe']:7.3f} {r['oos_sharpe_gross']:7.3f} "
              f"{str(r['walk_forward_sharpe'])[:6]:>7} {r['trades_count']:5d} {r['turnover_annualized']:7.1f} {r['max_drawdown_pct']:7.1f}")
    except Exception as e:
        print(f"{name:4} ERR {type(e).__name__}: {str(e)[:80]}")
