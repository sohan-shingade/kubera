import importlib.util, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

UNI=("11-name alt perp basket: ARB-PERP, AVAX-PERP, BNB-PERP, DOGE-PERP, "
     "INJ-PERP, LINK-PERP, OP-PERP, SEI-PERP, SUI-PERP, TIA-PERP, XRP-PERP; "
     "Pyth-priced, weekend calendar long/short, executed on Hyperliquid")
base=dict(start_date="2023-11-01",end_date="2026-03-13",initial_capital=10000.0,
          universe=UNI,store_path="data/flint.duckdb",
          raw_output_dir="firm/research/_scratch/_altwkend/raw",include_funding=True)

# monkeypatch defaults by writing tmp strategy files per variant
SRC=Path("firm/research/_scratch/_altwkend/strategy.py").read_text()
variants={
 "v2_g0.40_both":"gross_frac: float = 0.40,\n        long_saturday: bool = True,\n        short_sunday: bool = True,",
 "v3_g0.60_both":"gross_frac: float = 0.60,\n        long_saturday: bool = True,\n        short_sunday: bool = True,",
 "v4_satonly":"gross_frac: float = 0.50,\n        long_saturday: bool = True,\n        short_sunday: bool = False,",
 "v5_sunonly":"gross_frac: float = 0.50,\n        long_saturday: bool = False,\n        short_sunday: bool = True,",
}
orig="gross_frac: float = 0.50,\n        long_saturday: bool = True,\n        short_sunday: bool = True,"
for name,repl in variants.items():
    p=Path(f"firm/research/_scratch/_altwkend/_v_{name}.py")
    p.write_text(SRC.replace(orig,repl))
    r=run_backtest(p,base)
    print(f"{name}: net={r.get('oos_sharpe'):.3f} gross={r.get('oos_sharpe_gross'):.3f} tr={r.get('trades_count')} to={r.get('turnover_annualized'):.0f}")
