import json, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

UNIV = ("XRP-PERP, SUI-PERP, TIA-PERP, OP-PERP, INJ-PERP, SEI-PERP, DOGE-PERP "
        "basket on Hyperliquid")
SP = Path("firm/research/_scratch/_altwkcalbsk/strategy.py")

def go(start, end, tag):
    r = run_backtest(SP, {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0,
        "universe": UNIV,
        "store_path": "data/flint.duckdb",
        "raw_output_dir": "firm/research/_scratch/_altwkcalbsk/raw",
        "include_funding": True,
    })
    print(f"[{tag}] net={r['oos_sharpe']:.4f} gross={r['oos_sharpe_gross']:.4f} "
          f"trades={r['trades_count']} turn={r['turnover_annualized']:.1f} "
          f"dd={r['max_drawdown_pct']:.1f} ret={r['total_return_pct']:.1f}")
    return r

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "full"
    if mode == "full":
        r = go("2023-11-01", "2026-03-15", "FULL")
        Path("firm/research/_scratch/_altwkcalbsk/prelim_backtest.json").write_text(
            json.dumps(r, indent=2, default=str))
    elif mode == "split":
        go("2023-11-01", "2025-06-01", "IS")
        go("2025-06-01", "2026-03-15", "OOS")
