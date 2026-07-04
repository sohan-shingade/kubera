from pathlib import Path
from orchestrator.flint_bridge import run_backtest
import importlib, sys

base = dict(start_date="2023-11-01", end_date="2026-03-21", initial_capital=10_000.0,
            universe="ETH-PERP on Hyperliquid", store_path="data/flint.duckdb",
            raw_output_dir="firm/signals/_scratch/_ethrangerev/raw", include_funding=True)

# patch params by editing class defaults via env-free approach: write temp variants
import textwrap
variants = [("N72_H12", 72, 12), ("N168_H12", 168, 12)]
src = Path("firm/signals/_scratch/_ethrangerev/strategy.py").read_text()
for tag, N, H in variants:
    s = src.replace("N: int = 168", f"N: int = {N}").replace("H: int = 24", f"H: int = {H}")
    p = Path(f"firm/signals/_scratch/_ethrangerev/_v_{tag}.py"); p.write_text(s)
    r = run_backtest(p, base)
    print(f"{tag:10} oos={r.get('oos_sharpe'):.3f} trades={r.get('trades_count')} turn={r.get('turnover_annualized',0):.0f}")
