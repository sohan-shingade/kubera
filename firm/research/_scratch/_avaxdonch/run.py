import json, re, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

base = Path("firm/research/_scratch/_avaxdonch/strategy.py").read_text()
outdir = Path("firm/research/_scratch/_avaxdonch")

def patched(ch, tv):
    s = base
    s = re.sub(r"channel_h: int = \d+", f"channel_h: int = {ch}", s)
    s = re.sub(r"target_daily_vol: float = [0-9.]+", f"target_daily_vol: float = {tv}", s)
    p = outdir / f"_v_{ch}_{int(tv*1000)}.py"
    p.write_text(s)
    return p

variants = [(ch, tv) for ch in (168, 240, 336) for tv in (0.009, 0.012)]
cfg = dict(start_date="2023-11-01", end_date="2026-03-23", initial_capital=10_000.0,
           universe="AVAX-PERP on Hyperliquid", store_path="data/flint.duckdb",
           raw_output_dir=str(outdir/"raw"), include_funding=True)

results = []
for ch, tv in variants:
    p = patched(ch, tv)
    try:
        r = run_backtest(p, cfg)
        row = (ch, tv, round(r["oos_sharpe"],3), round(r.get("oos_sharpe_gross",0),3),
               r["trades_count"], round(r["max_drawdown_pct"],1), round(r["turnover_annualized"],1),
               round(r["total_return_pct"],1))
        print("OK", row)
        results.append((ch,tv,r))
    except Exception as e:
        print("ERR", ch, tv, repr(e)[:200])
json.dump({f"{ch}_{tv}": {k:v for k,v in r.items()} for ch,tv,r in results},
          open(outdir/"all_variants.json","w"), indent=1, default=str)
