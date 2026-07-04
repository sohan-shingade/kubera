import json, itertools
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

UNIV = ("16-name alt perp panel: ARB-PERP, AVAX-PERP, BNB-PERP, BONK-PERP, "
        "DOGE-PERP, INJ-PERP, JUP-PERP, LINK-PERP, OP-PERP, PYTH-PERP, "
        "RENDER-PERP, SEI-PERP, SUI-PERP, TIA-PERP, WIF-PERP, XRP-PERP; "
        "Pyth-priced, dollar-neutral cross-sectional, executed on Hyperliquid")

SP = "firm/research/_scratch/altfip/strategy.py"

def base_cfg(end, tag):
    return dict(start_date="2023-11-01", end_date=end, initial_capital=10_000.0,
                universe=UNIV, store_path="data/flint.duckdb",
                raw_output_dir=f"firm/research/_scratch/altfip/raw_{tag}",
                include_funding=False)

# The 4 pre-registered variants are param combos; the strategy reads defaults,
# so we patch the source per-variant via class attrs is not possible through the
# bridge -> instead bridge instantiates with defaults. We edit defaults by
# generating temp strategy files.
import re
SRC = Path(SP).read_text()

def variant_src(W, K):
    s = SRC.replace("formation_days: int = 21", f"formation_days: int = {W}")
    s = s.replace("n_legs: int = 3", f"n_legs: int = {K}")
    return s

results = {}
for W, K in itertools.product((14, 21), (2, 3)):
    tag = f"W{W}_K{K}"
    p = Path(f"firm/research/_scratch/altfip/strat_{tag}.py")
    p.write_text(variant_src(W, K))
    r = run_backtest(p, base_cfg("2026-03-13", tag))
    results[tag] = dict(net=r["oos_sharpe"], gross=r.get("oos_sharpe_gross"),
                        trades=r["trades_count"], dd=r["max_drawdown_pct"],
                        turn=r["turnover_annualized"], tot=r["total_return_pct"])
    print(tag, json.dumps(results[tag]))

print("=== SUMMARY ===")
for t, v in sorted(results.items(), key=lambda kv: -(kv[1]['net'] or -9)):
    print(t, v)
Path("firm/research/_scratch/altfip/sweep.json").write_text(json.dumps(results, indent=1))
