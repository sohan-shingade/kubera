import json, re
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_ethdhtsmom")
SRC = (BASE / "strategy.py").read_text()

def make_variant(nf, ns, tv, lo):
    s = SRC
    s = re.sub(r"n_fast: int = \d+", f"n_fast: int = {nf}", s)
    s = re.sub(r"n_slow: int = \d+", f"n_slow: int = {ns}", s)
    s = re.sub(r"target_vol: float = [\d.]+", f"target_vol: float = {tv}", s)
    s = re.sub(r"long_only: bool = \w+", f"long_only: bool = {lo}", s)
    p = BASE / f"_v_{nf}_{ns}_{tv}_{lo}.py"
    p.write_text(s)
    return p

def run(p, start, end):
    cfg = {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0,
        "universe": "ETH-PERP on Hyperliquid",
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"),
        "include_funding": True,
    }
    try:
        r = run_backtest(p, cfg)
        return (round(r["oos_sharpe"],3), r.get("trades_count"), round(r.get("turnover_annualized",0),1))
    except Exception as e:
        return ("ERR", str(e)[:90], "")

# frozen 6 variants: (nf, ns, tv, long_only)
VARIANTS = [
    (168, 336, 0.20, "False"),  # core
    (168, 336, 0.30, "False"),
    (168, 336, 0.15, "False"),
    (336, 504, 0.20, "False"),
    (84,  168, 0.20, "False"),
    (168, 336, 0.20, "True"),   # LO baseline
]

FULL = ("2023-11-01", "2026-03-01")
H1   = ("2023-11-01", "2025-01-01")
H2   = ("2025-01-01", "2026-03-01")

print(f"{'variant':28} {'FULL':>22} {'H1':>22} {'H2':>22}")
for nf, ns, tv, lo in VARIANTS:
    p = make_variant(nf, ns, tv, lo)
    full = run(p, *FULL)
    h1 = run(p, *H1)
    h2 = run(p, *H2)
    tag = f"nf{nf}/ns{ns}/tv{tv}/{'LO' if lo=='True' else 'LS'}"
    print(f"{tag:28} {str(full):>22} {str(h1):>22} {str(h2):>22}")
