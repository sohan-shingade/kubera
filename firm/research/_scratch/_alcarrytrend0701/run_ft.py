import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_alcarrytrend0701/strategy_ft.py")
SRC = BASE.read_text()
OUT = Path("firm/research/_scratch/_alcarrytrend0701")
WIN = {"full": ("2023-11-01", "2026-04-01"), "IS": ("2023-11-01", "2025-01-15"),
       "OOS": ("2025-01-15", "2026-04-01")}

def variant(market, zin=None):
    s = SRC.replace('MARKET = "AVAX-PERP"', f'MARKET = "{market}"')
    tag = market
    if zin is not None:
        s = s.replace("z_in: float = 1.5", f"z_in: float = {zin}")
        tag += f"_z{zin}"
    p = OUT / f"_ft_{tag}.py"; p.write_text(s); return p

def run(p, market, win):
    a, b = WIN[win]
    return run_backtest(p, {"start_date": a, "end_date": b, "initial_capital": 10_000.0,
        "universe": f"{market} on Hyperliquid", "store_path": "data/flint.duckdb",
        "raw_output_dir": str(OUT / "raw"), "include_funding": True})

res = {}
for m in ("AVAX-PERP", "LINK-PERP"):
    r = run(variant(m), m, "full"); res[m] = {"full": r}
    print(f"{m} z1.5 full: net {r['oos_sharpe']:.3f} gross {r['oos_sharpe_gross']:.3f} "
          f"trd {r['trades_count']} turn {r['turnover_annualized']:.0f}x dd {r['max_drawdown_pct']:.1f}%")

best = max(res, key=lambda m: res[m]["full"]["oos_sharpe"])
print("BEST:", best)
p = variant(best)
for w in ("IS", "OOS"):
    r = run(p, best, w); res[best][w] = r
    print(f"{best} z1.5 {w}: net {r['oos_sharpe']:.3f} gross {r['oos_sharpe_gross']:.3f} trd {r['trades_count']}")
r = run(variant(best, 2.0), best, "full"); res[best]["z2.0_full"] = r
print(f"{best} z2.0 full: net {r['oos_sharpe']:.3f} trd {r['trades_count']}")
(OUT / "explore_ft.json").write_text(json.dumps(res, indent=2, default=str))
print("best=", best)
