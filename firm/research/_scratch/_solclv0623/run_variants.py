"""5 pre-registered CLV-reversion variants through the bridge. full/IS/OOS each."""
import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_solclv0623/strategy.py")
SRC = BASE.read_text()
TMP = Path("firm/research/_scratch/_solclv0623/_variant.py")
RAW = "firm/research/_scratch/_solclv0623/raw"

WINDOWS = {
    "full": ("2023-11-01", "2026-03-15"),
    "is":   ("2023-11-01", "2025-08-31"),
    "oos":  ("2025-09-01", "2026-03-15"),
}

# (market, enter, exit, classname-token)
VARIANTS = [
    ("SOL-PERP", 0.25, 0.75),
    ("SOL-PERP", 0.20, 0.80),
    ("SOL-PERP", 0.30, 0.70),
    ("ETH-PERP", 0.25, 0.75),
    ("BNB-PERP", 0.25, 0.75),
]

def make(mkt, en, ex):
    code = re.sub(r"enter: float = [\d.]+", f"enter: float = {en}", SRC)
    code = re.sub(r"exit: float = [\d.]+", f"exit: float = {ex}", code)
    # market only matters via universe config; strategy is market-agnostic
    TMP.write_text(code)

def run_one(mkt, win):
    s, e = WINDOWS[win]
    cfg = dict(start_date=s, end_date=e, initial_capital=10_000.0,
               universe=f"{mkt} on Hyperliquid", store_path="data/flint.duckdb",
               raw_output_dir=RAW, include_funding=True)
    r = run_backtest(TMP, cfg)
    return dict(net=round(r["oos_sharpe"],3), gross=round(r["oos_sharpe_gross"],3),
                trades=r["trades_count"], turn=round(r["turnover_annualized"],1),
                dd=round(r["max_drawdown_pct"],1), ret=round(r["total_return_pct"],1))

out=[]
for mkt,en,ex in VARIANTS:
    make(mkt,en,ex)
    row={"mkt":mkt,"enter":en,"exit":ex}
    for w in ("full","is","oos"):
        try: row[w]=run_one(mkt,w)
        except Exception as ex2: row[w]={"err":str(ex2)[:140]}
    out.append(row); print(json.dumps(row))
Path("firm/research/_scratch/_solclv0623/variants_result.json").write_text(json.dumps(out,indent=2))
print("DONE")
