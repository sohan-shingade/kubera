import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

SRC = Path("firm/research/_scratch/_ethdonch0630/strategy.py")
base = SRC.read_text()
windows = {
    "IS":   ("2023-11-01", "2025-01-15"),
    "OOS":  ("2025-01-15", "2026-04-01"),
    "FULL": ("2023-11-01", "2026-04-01"),
}
for N in (96, 168, 240):
    code = re.sub(r"channel: int = \d+", f"channel: int = {N}", base)
    tmp = Path(f"firm/research/_scratch/_ethdonch0630/_v{N}.py")
    tmp.write_text(code)
    for wname,(s,e) in windows.items():
        try:
            r = run_backtest(tmp, {
                "start_date": s, "end_date": e,
                "initial_capital": 10_000.0,
                "universe": "ETH-PERP on Hyperliquid",
                "store_path": "data/flint.duckdb",
                "raw_output_dir": "firm/research/_scratch/_ethdonch0630/raw",
            })
            print(f"N={N:3d} {wname:4s} rf_sharpe={r['oos_sharpe']:+.3f} gross={r['oos_sharpe_gross']:+.3f} "
                  f"trades={r['trades_count']:4d} ret%={r['total_return_pct']:+.1f} "
                  f"turn={r['turnover_annualized']:.0f} dd%={r['max_drawdown_pct']:.1f}")
        except Exception as ex:
            print(f"N={N:3d} {wname:4s} ERROR {type(ex).__name__}: {ex}")
