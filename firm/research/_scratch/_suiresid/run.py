import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_suiresid/strategy.py").read_text()
UNIV = "SUI-PERP, ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, XRP-PERP on Hyperliquid"
TMP = Path("firm/research/_scratch/_suiresid/_tmp.py")

def variant_src(horizon, cont):
    s = BASE
    s = re.sub(r"horizon_days: int = \d+", f"horizon_days: int = {horizon}", s)
    s = re.sub(r"continuation: bool = \w+", f"continuation: bool = {cont}", s)
    return s

def run(start, end, label):
    r = run_backtest(TMP, {
        "start_date": start, "end_date": end, "initial_capital": 10_000.0,
        "universe": UNIV, "store_path": "data/flint.duckdb",
        "raw_output_dir": "firm/research/_scratch/_suiresid/raw",
        "include_funding": True,
    })
    return r

FULL=("2023-11-01","2026-03-21"); IS=("2023-11-01","2025-01-10"); OOS=("2025-01-10","2026-03-21")
rows=[]
for cont in (True, False):
    for H in (3,5,7):
        TMP.write_text(variant_src(H, cont))
        f=run(*FULL,"full"); i=run(*IS,"is"); o=run(*OOS,"oos")
        rows.append((cont,H,f["oos_sharpe"],f["trades_count"],f["turnover_annualized"],f["max_drawdown_pct"],i["oos_sharpe"],o["oos_sharpe"]))
        print(f"cont={cont} H={H}d | FULL sharpe={f['oos_sharpe']:.3f} tr={f['trades_count']} turn={f['turnover_annualized']:.0f}x dd={f['max_drawdown_pct']:.1f}% | IS={i['oos_sharpe']:.3f} OOS={o['oos_sharpe']:.3f}", flush=True)
print("\n=== summary (cont,H,full,tr,turn,dd,IShalf,OOShalf) ===")
for r in rows: print(r)
