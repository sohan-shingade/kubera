"""Bridge harness: test 4 pre-registered variants, full-window + date-split."""
import json
import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_altvtsmom0626")
STRAT = BASE / "strategy.py"
src0 = STRAT.read_text()

FULL = ("2023-11-01", "2026-03-28")
IS = ("2023-11-01", "2025-03-01")
OOS = ("2025-03-01", "2026-03-28")

VARIANTS = [(m, f) for m in ("PYTH-PERP", "JUP-PERP") for f in (336, 168)]


def patch(market, formation):
    s = src0
    s = re.sub(r'market: str = "[^"]+"', f'market: str = "{market}"', s)
    s = re.sub(r"formation_h: int = \d+", f"formation_h: int = {formation}", s)
    s = re.sub(r"vol_window_h: int = \d+", f"vol_window_h: int = {formation}", s)
    STRAT.write_text(s)


def run(market, label, window):
    cfg = {
        "start_date": window[0],
        "end_date": window[1],
        "initial_capital": 10_000.0,
        "universe": f"{market} on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"),
        "include_funding": True,
    }
    r = run_backtest(STRAT, cfg)
    return {
        "label": label,
        "oos_sharpe": r["oos_sharpe"],
        "gross": r["oos_sharpe_gross"],
        "trades": r["trades_count"],
        "turnover": round(r["turnover_annualized"], 1),
        "ret_pct": round(r["total_return_pct"], 1),
        "maxdd_pct": round(r["max_drawdown_pct"], 1),
        "period": r["oos_period"],
    }


results = []
for market, formation in VARIANTS:
    patch(market, formation)
    tag = f"{market.split('-')[0]}-f{formation}"
    try:
        full = run(market, "full", FULL)
        is_ = run(market, "IS", IS)
        oos = run(market, "OOS", OOS)
        row = {"variant": tag, "full": full, "IS": is_, "OOS": oos}
    except Exception as e:
        row = {"variant": tag, "error": str(e)[:200]}
    print(json.dumps(row, indent=2))
    results.append(row)

STRAT.write_text(src0)  # restore
(BASE / "results.json").write_text(json.dumps(results, indent=2))
print("\n=== SUMMARY ===")
for r in results:
    if "error" in r:
        print(r["variant"], "ERR", r["error"])
    else:
        print(r["variant"],
              "full", round(r["full"]["oos_sharpe"], 2), "tr", r["full"]["trades"],
              "| IS", round(r["IS"]["oos_sharpe"], 2),
              "| OOS", round(r["OOS"]["oos_sharpe"], 2),
              "| turn", r["full"]["turnover"])
