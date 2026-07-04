import json, re, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/signals/_scratch_alice_maxlott")
SRC = (BASE / "strategy.py").read_text()
UNIV = ("16-name alt perp panel: ARB-PERP, AVAX-PERP, BNB-PERP, BONK-PERP, "
        "DOGE-PERP, INJ-PERP, JUP-PERP, LINK-PERP, OP-PERP, PYTH-PERP, "
        "RENDER-PERP, SEI-PERP, SUI-PERP, TIA-PERP, WIF-PERP, XRP-PERP; "
        "dollar-neutral cross-sectional on Hyperliquid")

def variant(window_days, maxk):
    code = re.sub(r"window_days: int = \d+", f"window_days: int = {window_days}", SRC)
    code = re.sub(r"maxk: int = \d+", f"maxk: int = {maxk}", code)
    p = BASE / f"_v_w{window_days}_k{maxk}.py"
    p.write_text(code)
    return p

def run(p, start, end, tag):
    res = run_backtest(p, {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0, "universe": UNIV,
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"),
        "include_funding": True,
    })
    print(f"{tag}: oos={res['oos_sharpe']:.3f} gross={res.get('oos_sharpe_gross'):.3f} "
          f"dd={res['max_drawdown_pct']:.1f} to={res['turnover_annualized']:.1f} "
          f"trades={res['trades_count']} ret={res['total_return_pct']:.1f}")
    return res

GRID = [(30,1),(60,1),(30,3),(60,3)]
full = {}
for w,k in GRID:
    p = variant(w,k)
    full[(w,k)] = run(p, "2023-11-01", "2026-03-13", f"FULL w{w}k{k}")
json.dump({f"w{w}k{k}":{"oos":v["oos_sharpe"],"gross":v.get("oos_sharpe_gross"),
           "dd":v["max_drawdown_pct"],"to":v["turnover_annualized"],
           "trades":v["trades_count"]} for (w,k),v in full.items()},
          open(BASE/"grid_full.json","w"), indent=2)
