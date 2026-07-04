import json
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_linkbrk0624")
SP = BASE / "strategy.py"


def bt(start, end, tag):
    cfg = {
        "start_date": start,
        "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "LINK-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"),
        "include_funding": True,
        "resolution_s": 3600,
    }
    r = run_backtest(SP, cfg)
    print(f"[{tag}] {start}->{end}  oos_sharpe(rf-adj)={r['oos_sharpe']:.3f} "
          f"gross={r['oos_sharpe_gross']:.3f} trades={r['trades_count']} "
          f"turn={r['turnover_annualized']:.1f} ret={r['total_return_pct']:.1f}% "
          f"dd={r['max_drawdown_pct']:.1f}%")
    return r


if __name__ == "__main__":
    full = bt("2023-11-01", "2026-03-26", "FULL")
    is_r = bt("2023-11-01", "2025-09-30", "IS")
    oos = bt("2025-10-01", "2026-03-26", "OOS")
    (BASE / "results.json").write_text(json.dumps(
        {"full": full, "is": is_r, "oos": oos}, indent=2, default=str))
