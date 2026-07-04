import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_altpumpfade")
TMPL = (BASE / "flush_tmpl.py").read_text()
MARKETS = ["ARB-PERP", "AVAX-PERP", "SEI-PERP", "INJ-PERP"]
LB, HOLD = 48, 72
THRS = [-0.10, -0.15]
START, END = "2023-11-01", "2024-12-31"   # shorter IS (no OOS overlap)

def render(thr):
    p = BASE / "_runf.py"
    p.write_text(TMPL.replace("__LB__", repr(LB)).replace("__THR__", repr(thr)).replace("__HOLD_H__", repr(HOLD)))
    return p

print(f"{'market':12} {'thr':6} {'sharpe':>7} {'trades':>6} {'turn':>7} {'ret%':>8}")
for mkt in MARKETS:
    for thr in THRS:
        sp = render(thr)
        try:
            r = run_backtest(sp, {"start_date": START, "end_date": END, "initial_capital": 10_000.0,
                "universe": f"{mkt} on Hyperliquid", "store_path": "data/flint.duckdb",
                "raw_output_dir": str(BASE / "rawis"), "include_funding": False})
            print(f"{mkt:12} {thr:<6} {r['oos_sharpe']:7.3f} {r['trades_count']:6d} {r['turnover_annualized']:7.1f} {r['total_return_pct']:8.1f}")
        except Exception as e:
            print(f"{mkt:12} {thr:<6} ERR {str(e)[:50]}")
