"""One-off: any strategy whose stage is paper_trading (or above) but
venue_paper_id is NULL got there via auto-promoter advancing stage
WITHOUT ever calling bridge.start_paper. Backfill: call start_paper
for each, persist the new venue_paper_id.

Cause: pre-2026-04-22, Tech called start_paper at FILE time (with the
gate). When we lowered the bt_to_paper threshold mid-run, the auto-
promoter re-evaluated existing 'backtested' rows and advanced their
stage — but auto-promoter doesn't call start_paper. Result: stage flag
in ledger says paper_trading but no flint session exists.

Long-term fix: patch auto-promoter to call start_paper whenever it
advances a strategy from backtested → paper_trading and venue_paper_id
is still NULL. This script handles the one-off cleanup.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator.ledger import ledger
from orchestrator import flint_bridge
from orchestrator import strategy_config as _sc


def main() -> None:
    with ledger() as conn:
        rows = conn.execute(
            "SELECT strategy_id, parent_signal_id, strategy_name, stage "
            "FROM strategies "
            "WHERE stage IN ('paper_trading','live_simulated','live_real') "
            "  AND venue_paper_id IS NULL"
        ).fetchall()
        rows = [dict(r) for r in rows]

    print(f"Backfilling paper sessions for {len(rows)} stuck strategies")
    if not rows:
        print("  (nothing to do)")
        return

    started = 0
    failed = 0
    for r in rows:
        strat_id = r["strategy_id"]
        parent = r["parent_signal_id"]
        name = r["strategy_name"] or strat_id[:14]
        print(f"\n=== {strat_id} ({name}) — stage={r['stage']} ===")

        strat_py = ROOT / "firm" / "strategies" / strat_id / "strategy.py"
        if not strat_py.exists():
            print(f"  SKIP — strategy.py not found")
            failed += 1
            continue

        # Pull market from parent signal
        sig_dir = ROOT / "firm" / "signals" / parent
        sig_json_path = sig_dir / "signal.json"
        market = "SOL-PERP"
        if sig_json_path.exists():
            try:
                d = json.loads(sig_json_path.read_text())
                u = d.get("universe", {}).get("specification", "")
                # First XXX-PERP token in the universe spec
                import re
                m = re.search(r"\b([A-Z0-9]+-PERP)\b", u)
                if m:
                    market = m.group(1)
            except Exception:
                pass

        # Build paper config from strategy_config.yaml defaults.
        # Venue comes from the parent signal if available; falls back to
        # the first allowed venue in strategy_config (drift is blocked).
        signal_venues: list[str] = []
        if sig_json_path.exists():
            try:
                sig_data = json.loads(sig_json_path.read_text())
                signal_venues = (sig_data.get("universe") or {}).get("venues") or []
            except Exception:
                pass
        allowed_venues = [v for v in signal_venues if _sc.is_venue_allowed(v)]
        venue = allowed_venues[0] if allowed_venues else _sc.allowed_venues()[0]
        paper_config = _sc.default_paper_config()
        paper_config["venues"] = [venue]
        paper_config["market"] = market

        try:
            session_id = flint_bridge.start_paper(strat_py, paper_config)
        except Exception as e:
            print(f"  FAILED — start_paper raised: {type(e).__name__}: {e}")
            failed += 1
            continue

        # Persist
        with ledger() as conn:
            conn.execute(
                "UPDATE strategies SET venue_paper_id = ? WHERE strategy_id = ?",
                (session_id, strat_id),
            )
        print(f"  ✓ paper session {session_id} started on {market}")
        started += 1

    print(f"\nBackfill complete: {started} sessions started, {failed} failed")


if __name__ == "__main__":
    main()
