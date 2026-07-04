import sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_alresid0628")
src = (BASE / "strategy.py").read_text()

def run(market, z_scale, start, end, tag):
    txt = src.replace('market: str = "LINK-PERP"', f'market: str = "{market}"')
    txt = txt.replace("z_scale: float = 1.5", f"z_scale: float = {z_scale}")
    p = BASE / f"_tmp_{market.split('-')[0]}.py"
    p.write_text(txt)
    cfg = {
        "start_date": start, "end_date": end, "initial_capital": 10_000.0,
        "universe": f"{market}, BTC-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"),
        "include_funding": True,
    }
    try:
        r = run_backtest(p, cfg)
        print(f"{tag:24s} oos={r['oos_sharpe']:+.3f} gross={r['oos_sharpe_gross']:+.3f} "
              f"trades={r['trades_count']:5d} turn={r['turnover_annualized']:7.1f} "
              f"dd={r['max_drawdown_pct']:7.1f} ret={r['total_return_pct']:8.1f}")
        return r
    except Exception as e:
        print(f"{tag:24s} ERROR {type(e).__name__}: {e}")
        return None

if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "full"
    z = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
    FULL = ("2023-11-01", "2026-03-28")
    IS   = ("2023-11-01", "2025-01-15")
    OOS  = ("2025-01-16", "2026-03-28")
    if which == "full":
        for m in ["LINK-PERP", "ARB-PERP", "XRP-PERP"]:
            run(m, z, *FULL, f"{m} full z{z}")
    elif which == "split":
        m = sys.argv[2]
        run(m, z, *IS,  f"{m} IS z{z}")
        run(m, z, *OOS, f"{m} OOS z{z}")
