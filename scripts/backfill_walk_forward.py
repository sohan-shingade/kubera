"""One-off backfill: re-run every strategy at stage='backtested' on the
FULL data window AND compute real walk-forward, updating the persisted
oos_sharpe and walk_forward_sharpe.

Why: pre-2026-04-22, Tech evaluated only the post-cutoff slice (~3 months)
which gave noisy and often-negative Sharpe estimates that led to no
promotions. The 5 strategies filed at backtested (from older runs) all
show oos_sharpe NULL or NEGATIVE for that reason. With the new full-window
+ walk-forward path live, they deserve a re-evaluation before the operator
gives up on them.

Idempotent: re-running this overwrites the metrics with the latest
computation. Safe to run multiple times.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator.ledger import ledger
from orchestrator import flint_bridge


def main() -> None:
    with ledger() as conn:
        rows = conn.execute(
            "SELECT strategy_id, parent_signal_id, strategy_name, "
            "       oos_sharpe AS old_oos, walk_forward_sharpe AS old_wf "
            "FROM strategies WHERE stage = 'backtested' "
            "ORDER BY created_at"
        ).fetchall()
        rows = [dict(r) for r in rows]

    print(f"Backfilling walk-forward for {len(rows)} backtested strategies")
    print(f"  Tech window: sample_period.start → today")
    print(f"  Walk-forward: 5 folds, median replaces oos × 0.5 proxy")
    print()

    today = datetime.utcnow().strftime("%Y-%m-%d")
    updated = 0
    skipped = 0

    for r in rows:
        strat_id = r["strategy_id"]
        parent = r["parent_signal_id"]
        name = r["strategy_name"] or strat_id[:14]
        print(f"=== {strat_id} ({name}) ===")

        # Find the strategy.py
        strat_py = ROOT / "firm" / "strategies" / strat_id / "strategy.py"
        if not strat_py.exists():
            print(f"  SKIP — strategy.py not found at {strat_py}")
            skipped += 1
            continue

        # Find the parent signal's sample_period.start
        sig_dir = ROOT / "firm" / "signals" / parent
        sig_json_path = sig_dir / "signal.json"
        universe_spec = "SOL-PERP on Hyperliquid"  # default fallback
        bt_start = "2023-11-01"  # earliest data we have
        if sig_json_path.exists():
            try:
                d = json.loads(sig_json_path.read_text())
                ps = d.get("preliminary_stats", {})
                sample_period = ps.get("sample_period", {})
                bt_start = sample_period.get("start", bt_start)
                universe_spec = d.get("universe", {}).get("specification", universe_spec)
            except Exception as e:
                print(f"  WARN — couldn't parse signal.json: {e}")
        else:
            print(f"  no signal.json on disk; using defaults (start=2023-11-01, universe=SOL-PERP)")

        bt_config = {
            "start_date": bt_start,
            "end_date": today,
            "initial_capital": 10_000.0,
            "universe": universe_spec,
            "store_path": "./data/flint.duckdb",
            "raw_output_dir": str(ROOT / "firm" / "strategies" / strat_id / "raw_backfill"),
        }

        try:
            bt = flint_bridge.run_backtest(strat_py, bt_config)
        except Exception as e:
            print(f"  SKIP — full-window backtest failed: {type(e).__name__}: {e}")
            skipped += 1
            continue

        new_oos = float(bt.get("oos_sharpe") or 0.0)
        try:
            wf = flint_bridge.run_walk_forward(strat_py, bt_config, n_folds=5)
            new_wf_median = float(wf.get("median_sharpe") or 0.0)
            new_wf_min = float(wf.get("min_sharpe") or 0.0)
            fold_summary = [round(f["sharpe"], 2) for f in wf.get("folds", [])]
        except Exception as e:
            print(f"  walk-forward failed: {type(e).__name__}: {e}; using oos × 0.5 fallback")
            new_wf_median = new_oos * 0.5
            new_wf_min = new_wf_median
            fold_summary = []

        # Persist
        with ledger() as conn:
            conn.execute(
                "UPDATE strategies SET oos_sharpe = ?, walk_forward_sharpe = ? "
                "WHERE strategy_id = ?",
                (new_oos, new_wf_median, strat_id),
            )

        old_oos = r["old_oos"]
        old_wf = r["old_wf"]
        old_oos_str = f"{old_oos:+.3f}" if old_oos is not None else "NULL"
        old_wf_str = f"{old_wf:+.3f}" if old_wf is not None else "NULL"
        print(f"  oos_sharpe: {old_oos_str} → {new_oos:+.3f}")
        print(f"  walk_forward_sharpe: {old_wf_str} → {new_wf_median:+.3f} (min fold {new_wf_min:+.3f})")
        print(f"  folds: {fold_summary}  trades: {bt.get('trades_count', 0)}")
        # Promotion eligibility (current rule: 0.5 / 0.6)
        if new_oos >= 0.5 and new_wf_median >= 0.6:
            print(f"  ✓ CLEARS BOTH GATES — auto-promoter will pick this up next tick")
        elif new_oos >= 0.5:
            print(f"  ~ clears oos gate but walk-forward median {new_wf_median:.3f} < 0.6")
        elif new_wf_median >= 0.6:
            print(f"  ~ clears walk-forward but oos {new_oos:.3f} < 0.5")
        updated += 1
        print()

    print(f"Backfill complete: {updated} updated, {skipped} skipped")


if __name__ == "__main__":
    main()
