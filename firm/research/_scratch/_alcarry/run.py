import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_alcarry")
SRC = (BASE/"strategy.py").read_text()
MARKETS = ["ARB-PERP","AVAX-PERP","BNB-PERP","BTC-PERP","DOGE-PERP","ETH-PERP",
           "LINK-PERP","SOL-PERP","SUI-PERP","TIA-PERP","WIF-PERP","XRP-PERP"]
UNIV = ", ".join(MARKETS) + " on Hyperliquid"

def variant(fl, rb):
    t = SRC
    t = re.sub(r"funding_lookback: int = \d+", f"funding_lookback: int = {fl}", t)
    t = re.sub(r"rebalance_hours: int = \d+", f"rebalance_hours: int = {rb}", t)
    p = BASE/f"_v_fl{fl}_rb{rb}.py"
    p.write_text(t)
    return p

def cfg(start, end, raw):
    return {"start_date":start,"end_date":end,"initial_capital":10000.0,
            "universe":UNIV,"store_path":"data/flint.duckdb",
            "raw_output_dir":str(BASE/raw),"include_funding":True}

VARIANTS = [(72,24),(168,24),(72,168),(168,168)]
print("=== IS 2023-11-01 -> 2025-05-31 ===")
is_res = {}
for fl,rb in VARIANTS:
    p = variant(fl,rb)
    r = run_backtest(p, cfg("2023-11-01","2025-05-31",f"raw_is_{fl}_{rb}"))
    is_res[(fl,rb)] = r
    print(f"fl{fl} rb{rb}: oos_sharpe(IS)={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f}")

best = max(is_res, key=lambda k: is_res[k]['oos_sharpe'])
print("BEST IS variant:", best)
json.dump({f"{k[0]}_{k[1]}":v for k,v in is_res.items()}, open(BASE/"scan_is.json","w"), indent=2, default=str)
