import sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/signals/_scratch/_lvmr0624")
SRC = (BASE / "flush.py").read_text()
FULL = ("2023-11-01", "2026-03-26"); ISH = ("2023-11-01", "2025-01-15"); OOSH = ("2025-01-15", "2026-03-26")

def run(market, start, end, tag):
    src = SRC.replace('market: str = "LINK-PERP"', f'market: str = "{market}"')
    p = BASE / f"_f_{market}.py"; p.write_text(src)
    cfg = {"start_date": start, "end_date": end, "initial_capital": 10_000.0,
           "universe": f"{market} on Hyperliquid", "store_path": "data/flint.duckdb",
           "raw_output_dir": str(BASE / "raw"), "include_funding": True}
    try:
        r = run_backtest(p, cfg)
        print(f"{tag:22s} net={r['oos_sharpe']:+.3f} gross={r['oos_sharpe_gross']:+.3f} "
              f"trades={r['trades_count']:4d} turn={r['turnover_annualized']:6.1f} dd={r['max_drawdown_pct']:7.2f} ret={r['total_return_pct']:7.1f}")
        return r
    except Exception as e:
        print(f"{tag:22s} ERROR {type(e).__name__}: {e}"); return None
    finally:
        p.unlink(missing_ok=True)

mode = sys.argv[1]
if mode == "screen":
    for m in ["ETH-PERP","XRP-PERP","TIA-PERP","ARB-PERP","INJ-PERP"]:
        run(m, *FULL, f"{m} FULL")
elif mode == "halves":
    m = sys.argv[2]
    run(m, *FULL, f"{m} FULL"); run(m, *ISH, f"{m} IS"); run(m, *OOSH, f"{m} OOS")
