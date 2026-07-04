import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE = Path("firm/signals/_scratch_alice_maxlott")
SRC = (BASE/"strategy.py").read_text()
# swap measure: total trailing log-return (sum of daily rets) instead of top-k MAX.
# longs = lowest (losers), shorts = highest (winners) => short-term REVERSAL.
SRC = SRC.replace(
'''        rets = np.diff(np.log(np.array(closes, dtype=float)), axis=1)  # N x T
        k = max(1, min(self.maxk, rets.shape[1]))
        measure: Dict[str, float] = {}
        for i, m in enumerate(names):
            top = np.sort(rets[i])[-k:]  # k largest daily log-returns
            measure[m] = float(top.mean())
        return measure''',
'''        rets = np.diff(np.log(np.array(closes, dtype=float)), axis=1)  # N x T
        measure: Dict[str, float] = {}
        for i, m in enumerate(names):
            measure[m] = float(rets[i].sum())  # trailing total log-return
        return measure''')
UNIV = ("16-name alt perp panel: ARB-PERP, AVAX-PERP, BNB-PERP, BONK-PERP, "
        "DOGE-PERP, INJ-PERP, JUP-PERP, LINK-PERP, OP-PERP, PYTH-PERP, "
        "RENDER-PERP, SEI-PERP, SUI-PERP, TIA-PERP, WIF-PERP, XRP-PERP; "
        "dollar-neutral cross-sectional on Hyperliquid")
def run(w, start, end, tag):
    code = re.sub(r"window_days: int = \d+", f"window_days: int = {w}", SRC)
    p = BASE/f"_rev_w{w}.py"; p.write_text(code)
    r = run_backtest(p, {"start_date":start,"end_date":end,"initial_capital":10_000.0,
        "universe":UNIV,"store_path":"data/flint.duckdb",
        "raw_output_dir":str(BASE/"raw"),"include_funding":True})
    print(f"{tag}: oos={r['oos_sharpe']:.3f} gross={r.get('oos_sharpe_gross'):.3f} "
          f"dd={r['max_drawdown_pct']:.1f} to={r['turnover_annualized']:.1f} "
          f"trades={r['trades_count']} ret={r['total_return_pct']:.1f}")
    return r
for w in (7,14):
    run(w,"2023-11-01","2026-03-13",f"REV w{w}")
