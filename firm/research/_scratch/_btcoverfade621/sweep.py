"""Sweep pre-registered BTC overreaction-fade variants + both-halves date split."""
import json, re, tempfile
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_btcoverfade621/strategy.py")
SRC = BASE.read_text()

FULL = ("2023-11-01", "2026-03-20")
H1   = ("2023-11-01", "2025-01-10")   # IS half
H2   = ("2025-01-10", "2026-03-20")   # OOS half

# pre-registered: thr {2.0,2.5} x hold {24,48} = 4 LS variants (cap 6)
VARIANTS = [
    dict(thr=2.0, hold_hours=24),
    dict(thr=2.0, hold_hours=48),
    dict(thr=2.5, hold_hours=24),
    dict(thr=2.5, hold_hours=48),
]

def mkfile(params):
    code = SRC
    for k, v in params.items():
        code = re.sub(rf"(self\.{k} = ){k}\b", rf"\g<1>{k}", code)  # no-op, keep
    # patch __init__ defaults
    for k, v in params.items():
        code = re.sub(rf"({k}: [a-zA-Z]+ = )[0-9.]+", rf"\g<1>{v}", code, count=1)
    f = Path(tempfile.mkstemp(suffix=".py", dir=str(BASE.parent))[1])
    f.write_text(code)
    return f

def cfg(start, end, raw):
    return {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "BTC-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": raw,
        "include_funding": True,
        "resolution_s": 3600,
    }

for v in VARIANTS:
    f = mkfile(v)
    try:
        rf = run_backtest(f, cfg(*FULL, "/tmp/of_full"))
        r1 = run_backtest(f, cfg(*H1, "/tmp/of_h1"))
        r2 = run_backtest(f, cfg(*H2, "/tmp/of_h2"))
        print(f"thr={v['thr']} hold={v['hold_hours']}h | "
              f"FULL net={rf['oos_sharpe']:.3f} gross={rf['oos_sharpe_gross']:.3f} "
              f"tr={rf['trades_count']} turn={rf['turnover_annualized']:.0f} "
              f"dd={rf['max_drawdown_pct']:.1f} ret={rf['total_return_pct']:.1f} | "
              f"H1net={r1['oos_sharpe']:.3f}(tr{r1['trades_count']}) "
              f"H2net={r2['oos_sharpe']:.3f}(tr{r2['trades_count']})")
    except Exception as e:
        print(f"thr={v['thr']} hold={v['hold_hours']} ERR {e}")
    finally:
        f.unlink(missing_ok=True)
