import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE = Path("firm/research/_scratch/_alcarry")
MARKETS = ["ARB-PERP","AVAX-PERP","BNB-PERP","BTC-PERP","DOGE-PERP","ETH-PERP",
           "LINK-PERP","SOL-PERP","SUI-PERP","TIA-PERP","WIF-PERP","XRP-PERP"]
UNIV = ", ".join(MARKETS) + " on Hyperliquid"
def cfg(start,end,raw): return {"start_date":start,"end_date":end,"initial_capital":10000.0,
    "universe":UNIV,"store_path":"data/flint.duckdb","raw_output_dir":str(BASE/raw),"include_funding":True}
for fl,rb in [(168,24),(168,168)]:
    p = BASE/f"_v_fl{fl}_rb{rb}.py"
    r = run_backtest(p, cfg("2025-06-01","2026-03-24",f"raw_oos_{fl}_{rb}"))
    print(f"OOS fl{fl} rb{rb}: net={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.0f} dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}")
