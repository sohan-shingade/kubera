from pathlib import Path
from orchestrator.flint_bridge import run_backtest
UNI = ("ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, INJ-PERP, LINK-PERP, "
       "OP-PERP, SEI-PERP, SUI-PERP, TIA-PERP, XRP-PERP on Hyperliquid")
SP = Path("firm/research/_scratch/altdsv_strategy.py")
txt = SP.read_text().replace("semivar_window_days: int = 45","semivar_window_days: int = 60").replace("n_legs: int = 3","n_legs: int = 2")
p = Path("firm/research/_scratch/_oos_w60_k2.py"); p.write_text(txt)
for run in range(3):
    r = run_backtest(p, {"start_date":"2025-03-01","end_date":"2026-03-13","initial_capital":10_000.0,
        "universe":UNI,"store_path":"data/flint.duckdb","resolution_s":3600,"include_funding":True,
        "raw_output_dir":"firm/research/_scratch/raw_oos"})
    print(f"OOS run{run}: oos_sharpe={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} turn={r['turnover_annualized']:.1f} ret%={r['total_return_pct']:.1f} dd%={r['max_drawdown_pct']:.1f}")
