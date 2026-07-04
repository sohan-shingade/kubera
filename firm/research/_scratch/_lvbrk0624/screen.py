"""Screen the SUI-proven low-vol-breakout-continuation mechanism on 4 fresh markets.
Fixed param set, no tuning. Trust the bridge."""
from pathlib import Path
import json, sys

from orchestrator.flint_bridge import run_backtest

TEMPLATE = Path("firm/signals/sig_suilvbrk0623/strategy.py").read_text()

MARKETS = ["WIF-PERP", "BONK-PERP", "INJ-PERP", "TIA-PERP"]
OUT = Path("firm/research/_scratch/_lvbrk0624")

def make_strategy(mkt: str) -> Path:
    tag = mkt.split("-")[0].capitalize()
    src = TEMPLATE.replace('EXEC_MARKET = "SUI-PERP"', f'EXEC_MARKET = "{mkt}"')
    src = src.replace("class SuiLowVolBreakoutCont", f"class {tag}LowVolBreakoutCont")
    src = src.replace('return (\n            f"SuiLowVolBreakoutCont',
                      f'return (\n            f"{tag}LowVolBreakoutCont')
    p = OUT / f"strategy_{tag}.py"
    p.write_text(src)
    return p

results = {}
for mkt in MARKETS:
    p = make_strategy(mkt)
    try:
        r = run_backtest(p, {
            "start_date": "2023-11-01",
            "end_date": "2026-03-25",
            "initial_capital": 10_000.0,
            "universe": f"{mkt} on Hyperliquid",
            "store_path": "data/flint.duckdb",
            "raw_output_dir": str(OUT / f"raw_{mkt}"),
            "include_funding": True,
        })
        results[mkt] = {k: r.get(k) for k in
                        ("oos_sharpe","is_sharpe","sharpe","trades_count",
                         "total_return","max_drawdown","turnover_annualized")}
    except Exception as e:
        results[mkt] = {"ERROR": f"{type(e).__name__}: {e}"}
    print(mkt, results[mkt])

(OUT / "screen_results.json").write_text(json.dumps(results, indent=2))
