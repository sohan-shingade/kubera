# Quick: continuation gated to HIGH-ER (trending) regime — flip sign of reversion.
import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
SRC = Path("firm/signals/_scratch/_ethrangerev_0625/strategy.py").read_text()
TMP = Path("firm/signals/_scratch/_ethrangerev_0625/_contvar.py")

def make(market, er_min):
    s = SRC
    # flip entry sign: z>thr -> LONG (was SHORT), z<-thr -> SHORT
    s = s.replace("target = -1.0   # fade up-deviation -> short", "target = 1.0    # go with up-move -> long")
    s = s.replace("target = 1.0     # fade down-deviation -> long", "target = -1.0    # go with down-move -> short")
    # gate: ranging -> trending (ER >= er_min)
    s = s.replace("ranging = er < self.er_thr", f"ranging = er >= {er_min}")
    s = s.replace('MARKET = "ETH-PERP"', f'MARKET = "{market}"')
    # flip flips too
    s = s.replace("elif ranging and self._cur_frac > 0 and z > self.z_thr:\n                target = -1.0",
                  "elif ranging and self._cur_frac < 0 and z > self.z_thr:\n                target = 1.0")
    s = s.replace("elif ranging and self._cur_frac < 0 and z < -self.z_thr:\n                target = 1.0",
                  "elif ranging and self._cur_frac > 0 and z < -self.z_thr:\n                target = -1.0")
    return s

for market in ["ETH-PERP","LINK-PERP","BNB-PERP"]:
    for er_min in [0.10, 0.20]:
        TMP.write_text(make(market, er_min))
        r = run_backtest(TMP, {"start_date":"2025-03-01","end_date":"2026-03-27","initial_capital":10000.0,
            "universe":f"{market} on Hyperliquid","store_path":"data/flint.duckdb",
            "raw_output_dir":"firm/signals/_scratch/_ethrangerev_0625/raw_cont","include_funding":True})
        print(f"CONT {market} er>={er_min}: OOS sharpe={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.1f} dd={r['max_drawdown_pct']:.1f}")
