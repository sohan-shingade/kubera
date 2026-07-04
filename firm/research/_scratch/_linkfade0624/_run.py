import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE=Path("firm/research/_scratch/_linkfade0624"); SP=BASE/"strategy.py"
def bt(s,e,t):
    r=run_backtest(SP,{"start_date":s,"end_date":e,"initial_capital":10_000.0,"universe":"LINK-PERP on Hyperliquid","store_path":"data/flint.duckdb","raw_output_dir":str(BASE/"raw"),"include_funding":True,"resolution_s":3600})
    print(f"[{t}] sharpe={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.1f} ret={r['total_return_pct']:.1f}% dd={r['max_drawdown_pct']:.1f}%")
    return r
full=bt("2023-11-01","2026-03-26","FULL");is_r=bt("2023-11-01","2025-09-30","IS");oos=bt("2025-10-01","2026-03-26","OOS")
(BASE/"results.json").write_text(json.dumps({"full":full,"is":is_r,"oos":oos},indent=2,default=str))
