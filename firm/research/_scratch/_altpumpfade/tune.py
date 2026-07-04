import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_altpumpfade")
TMPL = (BASE / "strategy_tmpl.py").read_text()

MARKETS = ["SUI-PERP", "SEI-PERP", "INJ-PERP", "OP-PERP"]
THRS = [0.10, 0.15]
HOLD = 48

# IS window only
START, END = "2023-11-01", "2025-06-30"

def render(thr, hold):
    p = BASE / "_run.py"
    p.write_text(TMPL.replace("__PUMP_THR__", repr(thr)).replace("__HOLD_H__", repr(hold)))
    return p

print(f"{'market':12} {'thr':5} {'sharpe':>7} {'gross':>7} {'trades':>6} {'turn':>7} {'fund':>9} {'ret%':>7}")
for mkt in MARKETS:
    for thr in THRS:
        sp = render(thr, HOLD)
        try:
            r = run_backtest(sp, {
                "start_date": START, "end_date": END,
                "initial_capital": 10_000.0,
                "universe": f"{mkt} on Hyperliquid",
                "store_path": "data/flint.duckdb",
                "raw_output_dir": str(BASE / "raw"),
                "include_funding": True,
            })
            raw = json.loads(sorted((BASE/"raw").glob("backtest_raw_*.json"))[-1].read_text())
            fund = raw.get("funding_paid")
            print(f"{mkt:12} {thr:<5} {r['oos_sharpe']:7.3f} {r['oos_sharpe_gross']:7.3f} "
                  f"{r['trades_count']:6d} {r['turnover_annualized']:7.1f} {fund:9.1f} {r['total_return_pct']:7.1f}")
        except Exception as e:
            print(f"{mkt:12} {thr:<5} ERROR {type(e).__name__}: {str(e)[:60]}")
