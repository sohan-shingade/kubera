from pathlib import Path
from orchestrator.flint_bridge import run_backtest

UNI = ("ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, INJ-PERP, LINK-PERP, "
       "OP-PERP, SEI-PERP, SUI-PERP, TIA-PERP, XRP-PERP on Hyperliquid")
SP = Path("firm/research/_scratch/altdsv_strategy.py")

def base(strat_src, w, k):
    txt = SP.read_text()
    txt = txt.replace("semivar_window_days: int = 45", f"semivar_window_days: int = {w}")
    txt = txt.replace("n_legs: int = 3", f"n_legs: int = {k}")
    p = Path(f"firm/research/_scratch/_v_w{w}_k{k}.py"); p.write_text(txt); return p

for w in (30,45,60):
    for k in (2,3):
        p = base(None,w,k)
        r = run_backtest(p, {
            "start_date":"2023-11-01","end_date":"2025-03-01",
            "initial_capital":10_000.0,"universe":UNI,
            "store_path":"data/flint.duckdb","resolution_s":3600,
            "include_funding":True,
            "raw_output_dir":"firm/research/_scratch/raw_is",
        })
        print(f"IS w{w} k{k}: oos_sharpe={r['oos_sharpe']:.3f} gross={r['oos_sharpe_gross']:.3f} "
              f"trades={r['trades_count']} turn={r['turnover_annualized']:.1f} "
              f"ret%={r['total_return_pct']:.1f} dd%={r['max_drawdown_pct']:.1f}")
