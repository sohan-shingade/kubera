import re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest
BASE = Path("firm/research/_scratch/_suiresid/strategy.py").read_text()
UNIV = "SUI-PERP, ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, LINK-PERP, XRP-PERP on Hyperliquid"
TMP = Path("firm/research/_scratch/_suiresid/_tmp2.py")
def src(gf):
    s = re.sub(r"horizon_days: int = \d+", "horizon_days: int = 7", BASE)
    s = re.sub(r"continuation: bool = \w+", "continuation: bool = True", s)
    s = re.sub(r"gross_frac: float = [\d.]+", f"gross_frac: float = {gf}", s)
    return s
def run(start,end):
    return run_backtest(TMP, {"start_date":start,"end_date":end,"initial_capital":10000.0,
        "universe":UNIV,"store_path":"data/flint.duckdb",
        "raw_output_dir":"firm/research/_scratch/_suiresid/raw","include_funding":True})
FULL=("2023-11-01","2026-03-21"); IS=("2023-11-01","2025-01-10"); OOS=("2025-01-10","2026-03-21")
for gf in (0.50,0.40,0.34):
    TMP.write_text(src(gf))
    f=run(*FULL); i=run(*IS); o=run(*OOS)
    print(f"gf={gf} FULL sharpe={f['oos_sharpe']:.4f} gross={f['oos_sharpe_gross']:.3f} tr={f['trades_count']} turn={f['turnover_annualized']:.0f}x dd={f['max_drawdown_pct']:.1f}% ret={f['total_return_pct']:.0f}% | IS={i['oos_sharpe']:.3f} OOS={o['oos_sharpe']:.3f}",flush=True)
# reproducibility: run gf=0.40 full 3x
print("--- reproducibility (gf=0.40 full x3) ---")
TMP.write_text(src(0.40))
for k in range(3):
    f=run(*FULL); print(f"  run{k}: sharpe={f['oos_sharpe']:.6f} tr={f['trades_count']}",flush=True)
