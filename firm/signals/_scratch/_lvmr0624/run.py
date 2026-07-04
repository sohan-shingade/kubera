import json, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/signals/_scratch/_lvmr0624")
SRC = (BASE / "strategy.py").read_text()

FULL = ("2023-11-01", "2026-03-26")
ISH = ("2023-11-01", "2025-01-15")
OOSH = ("2025-01-15", "2026-03-26")

def run(market, z_entry, start, end, tag):
    src = SRC.replace('market: str = "AVAX-PERP"', f'market: str = "{market}"')
    src = src.replace("z_entry: float = 1.5", f"z_entry: float = {z_entry}")
    p = BASE / f"_tmp_{market}_{z_entry}.py"
    p.write_text(src)
    cfg = {
        "start_date": start, "end_date": end, "initial_capital": 10_000.0,
        "universe": f"{market} on Hyperliquid", "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"), "include_funding": True,
    }
    try:
        r = run_backtest(p, cfg)
        print(f"{tag:28s} net={r['oos_sharpe']:+.3f} gross={r['oos_sharpe_gross']:+.3f} "
              f"trades={r['trades_count']:4d} turn={r['turnover_annualized']:6.1f} "
              f"dd={r['max_drawdown_pct']:7.2f} ret={r['total_return_pct']:7.1f}")
        return r
    except Exception as e:
        print(f"{tag:28s} ERROR {type(e).__name__}: {e}")
        return None
    finally:
        p.unlink(missing_ok=True)

mode = sys.argv[1] if len(sys.argv) > 1 else "screen"
if mode == "screen":
    for m in ["ETH-PERP", "AVAX-PERP", "BNB-PERP"]:
        run(m, 1.5, *FULL, f"{m} full")
elif mode == "halves":
    m = sys.argv[2]
    run(m, 1.5, *FULL, f"{m} z1.5 FULL")
    run(m, 1.5, *ISH, f"{m} z1.5 IS")
    run(m, 1.5, *OOSH, f"{m} z1.5 OOS")
elif mode == "ze":
    m = sys.argv[2]
    for ze in [1.25, 2.0]:
        run(m, ze, *FULL, f"{m} z{ze} FULL")
        run(m, ze, *ISH, f"{m} z{ze} IS")
        run(m, ze, *OOSH, f"{m} z{ze} OOS")
