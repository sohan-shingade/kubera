import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_wkcalalt/strategy.py")
src = BASE.read_text()
markets = ["SEI-PERP", "OP-PERP", "TIA-PERP", "INJ-PERP", "SUI-PERP"]
windows = {
    "FULL": ("2023-11-01", "2026-03-15"),
    "IS":   ("2023-11-01", "2025-06-01"),
    "OOS":  ("2025-06-01", "2026-03-15"),
}
tmp = Path("firm/research/_scratch/_wkcalalt/_tmp.py")
out = {}
for mk in markets:
    msrc = src.replace('EXEC_MARKET = "SEI-PERP"', f'EXEC_MARKET = "{mk}"')
    tmp.write_text(msrc)
    out[mk] = {}
    for wname,(s,e) in windows.items():
        cfg = {
            "start_date": s, "end_date": e,
            "initial_capital": 10_000.0,
            "universe": f"{mk} on Hyperliquid",
            "store_path": "data/flint.duckdb",
            "raw_output_dir": "firm/research/_scratch/_wkcalalt/raw",
            "include_funding": True,
        }
        try:
            r = run_backtest(tmp, cfg)
            out[mk][wname] = {
                "oos_sharpe": round(r.get("oos_sharpe",0),3),
                "trades": r.get("trades_count"),
                "turn": round(r.get("turnover_annualized",0),1),
                "dd": round(r.get("max_drawdown_pct",0),1),
                "ret": round(r.get("total_return_pct",0),1),
            }
        except Exception as ex:
            out[mk][wname] = {"ERR": str(ex)[:120]}
    print(mk, json.dumps(out[mk]))
Path("firm/research/_scratch/_wkcalalt/scan.json").write_text(json.dumps(out, indent=2))
