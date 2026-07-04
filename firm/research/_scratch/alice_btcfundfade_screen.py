"""IS-only bridge screen of the 4 pre-registered BtcFundingExtremeFade variants.
Pre-reg: alice_2026-06-12_btcfundfade_prereg.md
IS window: 2023-11-01 -> 2025-05-31.
"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, ".")
import flint
print("flint:", flint.__file__, flush=True)
from orchestrator.flint_bridge import run_backtest

SRC = Path("firm/research/_scratch/alice_btcfundfade_strategy.py").read_text()
VARIANTS = [
    {"id": "v1", "z": 1.5, "s": 24},
    {"id": "v2", "z": 1.5, "s": 72},
    {"id": "v3", "z": 2.0, "s": 24},
    {"id": "v4", "z": 2.0, "s": 72},
]
out = {}
for v in VARIANTS:
    src = re.sub(r"z_threshold: float = [\d.]+", f"z_threshold: float = {v['z']}", SRC)
    src = re.sub(r"smooth_hours: int = \d+", f"smooth_hours: int = {v['s']}", src)
    p = Path(f"firm/research/_scratch/alice_btcfundfade_{v['id']}.py")
    p.write_text(src)
    try:
        r = run_backtest(p, {
            "start_date": "2023-11-01",
            "end_date": "2025-05-31",
            "initial_capital": 10_000.0,
            "universe": "BTC-PERP on Hyperliquid",
            "store_path": "data/flint.duckdb",
            "raw_output_dir": "firm/research/_scratch/alice_btcfundfade_raw",
            "include_funding": True,
        })
        out[v["id"]] = {"net": r["oos_sharpe"], "gross": r["oos_sharpe_gross"],
                        "trades": r["trades_count"], "turnover": r["turnover_annualized"],
                        "maxdd": r["max_drawdown_pct"], "totret": r["total_return_pct"]}
    except Exception as e:
        out[v["id"]] = {"error": str(e)[:300]}
    print(v["id"], "->", json.dumps(out[v["id"]]), flush=True)
Path("firm/research/_scratch/alice_btcfundfade_is.json").write_text(json.dumps(out, indent=2))
