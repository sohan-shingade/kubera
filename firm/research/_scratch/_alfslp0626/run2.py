import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
base = Path("firm/research/_scratch/_alfslp0626")
tmpl = (base / "strat_template.py").read_text()
def run(mkt, lev=0.45):
    sp = base / f"strat_{mkt.split('-')[0]}.py"
    sp.write_text(tmpl.replace("__MKT__", mkt).replace("leverage: float = 0.45", f"leverage: float = {lev}"))
    cfg = {"start_date":"2023-11-01","end_date":"2026-03-28","initial_capital":10_000.0,
           "universe":f"{mkt} on Hyperliquid","store_path":"data/flint.duckdb",
           "raw_output_dir":str(base/f"raw_{mkt.split('-')[0]}"),"include_funding":True}
    return run_backtest(sp, cfg)
for mkt in ["TIA-PERP","SEI-PERP","ARB-PERP","OP-PERP","BNB-PERP"]:
    try:
        r=run(mkt)
        print(f"{mkt}: oos={r.get('oos_sharpe'):.3f} gross={r.get('oos_sharpe_gross'):.3f} trades={r.get('trades_count')} dd={r.get('max_drawdown_pct'):.1f} turn={r.get('turnover_annualized'):.0f}")
    except Exception as e:
        print(f"{mkt}: ERR {type(e).__name__}: {e}")
