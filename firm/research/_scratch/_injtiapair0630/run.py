"""Sweep pre-registered grid (6 variants) + date-split the winner. Bridge truth."""
import json, re, sys
from pathlib import Path
from orchestrator.flint_bridge import run_backtest

BASE = Path("firm/research/_scratch/_injtiapair0630")
SRC = (BASE / "strategy.py").read_text()
UNIV = "INJ-PERP / TIA-PERP relative-value pair on Hyperliquid"
FULL = {"start_date": "2023-11-01", "end_date": "2026-03-30"}
SPLIT = "2025-01-15"  # date-split halves (same style as arboppair)


def variant_src(window, z_in):
    s = re.sub(r"window: int = \d+", f"window: int = {window}", SRC)
    s = re.sub(r"z_in: float = [\d.]+", f"z_in: float = {z_in}", s)
    return s


def bt(src, start, end, tag):
    p = BASE / f"_tmp_{tag}.py"
    p.write_text(src)
    r = run_backtest(p, {
        "start_date": start, "end_date": end,
        "initial_capital": 10_000.0, "universe": UNIV,
        "store_path": "data/flint.duckdb",
        "raw_output_dir": str(BASE / "raw"),
        "include_funding": True,
    })
    return {"oos_sharpe": r.get("oos_sharpe"), "gross": r.get("oos_sharpe_gross"),
            "trades": r.get("trades_count"), "dd": r.get("max_drawdown_pct"),
            "turn": r.get("turnover_annualized"), "wf": r.get("walk_forward_sharpe"),
            "_full": r}


if __name__ == "__main__":
    grid = [(w, z) for w in (168, 336) for z in (1.5, 2.0, 2.5)]
    results = {}
    for w, z in grid:
        tag = f"w{w}z{z}"
        r = bt(variant_src(w, z), FULL["start_date"], FULL["end_date"], tag)
        results[tag] = {k: r[k] for k in ("oos_sharpe", "gross", "trades", "dd", "turn", "wf")}
        print(tag, results[tag], flush=True)
    Path(BASE / "grid.json").write_text(json.dumps(results, indent=1))
    print("\n=== grid done ===")
