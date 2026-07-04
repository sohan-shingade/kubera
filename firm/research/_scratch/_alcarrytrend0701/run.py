"""Explore carry-gated trend across pre-registered variants via the real bridge."""
import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_alcarrytrend0701/strategy.py")
SRC = BASE.read_text()
OUT = Path("firm/research/_scratch/_alcarrytrend0701")

WINDOWS = {
    "full": ("2023-11-01", "2026-04-01"),
    "IS":   ("2023-11-01", "2025-01-15"),
    "OOS":  ("2025-01-15", "2026-04-01"),
}

def variant(market, gate_on):
    s = SRC.replace('MARKET = "AVAX-PERP"', f'MARKET = "{market}"')
    if not gate_on:
        s = s.replace("gate_on: bool = True", "gate_on: bool = False")
    p = OUT / f"_v_{market}_{'g1' if gate_on else 'g0'}.py"
    p.write_text(s)
    return p

def run(p, market, win):
    a, b = WINDOWS[win]
    r = run_backtest(p, {
        "start_date": a, "end_date": b,
        "initial_capital": 10_000.0,
        "universe": f"{market} on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(OUT / "raw"),
        "include_funding": True,
    })
    return r

results = {}
for market in ("AVAX-PERP", "LINK-PERP"):
    p = variant(market, True)
    r = run(p, market, "full")
    results[market] = {"full": r}
    print(f"{market} gate=ON full: net {r['oos_sharpe']:.3f} gross {r['oos_sharpe_gross']:.3f} "
          f"trd {r['trades_count']} turn {r['turnover_annualized']:.0f}x dd {r['max_drawdown_pct']:.1f}%")

# halves + ablation on the better market
best = max(results, key=lambda m: results[m]["full"]["oos_sharpe"])
print("BEST:", best)
p = variant(best, True)
for win in ("IS", "OOS"):
    r = run(p, best, win)
    results[best][win] = r
    print(f"{best} gate=ON {win}: net {r['oos_sharpe']:.3f} gross {r['oos_sharpe_gross']:.3f} trd {r['trades_count']}")
pa = variant(best, False)
r = run(pa, best, "full")
results[best]["ablation_gateoff_full"] = r
print(f"{best} gate=OFF full (ablation): net {r['oos_sharpe']:.3f} trd {r['trades_count']}")

(OUT / "explore_results.json").write_text(json.dumps(results, indent=2, default=str))
print("saved explore_results.json; best=", best)
