import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_btcskew")
SRC = (BASE / "strategy.py").read_text()

FULL = ("2023-11-01", "2025-10-26")
IS = ("2023-11-01", "2024-11-01")
OOS = ("2024-11-01", "2025-10-26")

def make(window, long_only):
    s = SRC.replace("window: int = 336", f"window: int = {window}")
    s = s.replace("long_only: bool = False", f"long_only: bool = {long_only}")
    p = BASE / f"_tmp_W{window}_{'L' if long_only else 'LS'}.py"
    p.write_text(s)
    return p

def bt(p, start, end):
    cfg = {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "BTC-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"),
        "include_funding": True,
    }
    try:
        r = run_backtest(p, cfg)
        return r
    except Exception as e:
        return {"error": str(e)[:160]}

rows = []
for window in (168, 336, 504):
    for long_only in (False, True):
        p = make(window, long_only)
        full = bt(p, *FULL)
        isr = bt(p, *IS)
        oosr = bt(p, *OOS)
        row = {
            "window": window, "long_only": long_only,
            "full_oos": round(full.get("oos_sharpe", float("nan")), 3) if "oos_sharpe" in full else full,
            "full_tr": full.get("trades_count"),
            "full_turn": round(full.get("turnover_annualized", 0), 1) if "turnover_annualized" in full else None,
            "full_dd": round(full.get("max_drawdown_pct", 0), 1) if "max_drawdown_pct" in full else None,
            "IS": round(isr.get("oos_sharpe", float("nan")), 3) if "oos_sharpe" in isr else isr,
            "OOS": round(oosr.get("oos_sharpe", float("nan")), 3) if "oos_sharpe" in oosr else oosr,
            "OOS_tr": oosr.get("trades_count"),
        }
        rows.append(row)
        print(json.dumps(row))

(BASE / "grid.json").write_text(json.dumps(rows, indent=2))
print("DONE")
