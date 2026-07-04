import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

tmpl = Path("firm/research/_scratch/_altvts0630/strat_tmpl.py").read_text()
mkts = ["LINK-PERP","TIA-PERP","JUP-PERP","PYTH-PERP"]
windows = {
    "full": ("2023-11-01","2026-03-31"),
    "is":   ("2023-11-01","2025-01-15"),
    "oos":  ("2025-01-16","2026-03-31"),
}
out = {}
for mk in mkts:
    src = re.sub(r'EXEC_MARKET = "[A-Z]+-PERP"', f'EXEC_MARKET = "{mk}"', tmpl)
    p = Path(f"firm/research/_scratch/_altvts0630/_s_{mk.split('-')[0]}.py")
    p.write_text(src)
    out[mk] = {}
    for wn,(s,e) in windows.items():
        try:
            r = run_backtest(p, {
                "start_date": s, "end_date": e, "initial_capital": 10000.0,
                "universe": f"{mk} on Hyperliquid", "store_path": "data/flint.duckdb",
                "raw_output_dir": f"firm/research/_scratch/_altvts0630/raw_{mk.split('-')[0]}_{wn}",
                "include_funding": False,
            })
            out[mk][wn] = {"rf": round(r["oos_sharpe"],3), "gross": round(r["oos_sharpe_gross"],3),
                           "trades": r["trades_count"], "to": round(r["turnover_annualized"],1),
                           "dd": round(r["max_drawdown_pct"],1), "ret": round(r["total_return_pct"],1)}
        except Exception as ex:
            out[mk][wn] = {"err": str(ex)[:80]}
    print(mk, out[mk])
Path("firm/research/_scratch/_altvts0630/scan_result.json").write_text(json.dumps(out, indent=2))
