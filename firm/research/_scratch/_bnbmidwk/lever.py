from pathlib import Path
from orchestrator.flint_bridge import run_backtest
src=Path("firm/research/_scratch/_bnbmidwk/strategy.py").read_text()
for gf in [0.85,0.75,0.65]:
    t=src.replace("gross_frac: float = 1.0,",f"gross_frac: float = {gf},")
    p=Path(f"firm/research/_scratch/_bnbmidwk/lev_{int(gf*100)}.py"); p.write_text(t)
    cfg=dict(start_date="2023-11-01", end_date="2026-03-10", initial_capital=10_000.0,
             universe="BNB-PERP on Hyperliquid", store_path="data/flint.duckdb",
             raw_output_dir="firm/research/_scratch/_bnbmidwk/raw", include_funding=True)
    r=run_backtest(p,cfg)
    print(f"gf{gf}","oos",round(r['oos_sharpe'],3),"dd",round(r['max_drawdown_pct'],2),
          "turn",round(r['turnover_annualized'],1),"tr",r['trades_count'])
