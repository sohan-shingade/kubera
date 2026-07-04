import pathlib
from orchestrator.flint_bridge import run_backtest
outdir=pathlib.Path("firm/research/_scratch/_btcfailbreak")
p=outdir/"_c_168_48_False.py"   # the IS standout
def run(s,e,lbl):
    cfg=dict(start_date=s,end_date=e,initial_capital=10000.0,
      universe="BTC-PERP on Hyperliquid",store_path="data/flint.duckdb",
      raw_output_dir=str(outdir/"raw"),include_funding=False,resolution_s=3600)
    r=run_backtest(p,dict(cfg))
    print(f"{lbl:22} net={r['oos_sharpe']:6.3f} gross={r['oos_sharpe_gross']:6.3f} tr={r['trades_count']:4d} turn={r['turnover_annualized']:6.1f} dd={r['max_drawdown_pct']:6.1f}")
run("2023-11-01","2024-11-01","IS (frozen)")
run("2024-11-01","2025-10-26","TRUE-OOS holdout")
run("2023-11-01","2025-10-26","FULL window")
