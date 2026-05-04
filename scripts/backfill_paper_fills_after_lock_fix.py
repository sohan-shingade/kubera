"""One-off backfill: re-ingest paper-trading fills from Flint after the
poll-lock bug fix.

Background. Until 2026-04-29, `_real_tick_paper_trading` opened the
shared `flint.duckdb` directly to read fills. While `flint serve` was
running, that throws

    IO Error: Could not set lock on file ".../flint.duckdb":
    Conflicting lock is held in ... (PID NNNN)

so every poll silently failed and `paper_fills` accumulated nothing.
The scheduler now polls Flint's HTTP API instead. Once-off cleanup:

  1. For every strategy in `paper_trading` with a `venue_paper_id`:
       - Preserve any non-zero `paper_pnl_usd` by rolling it into
         `paper_pnl_baseline_usd` (the kubera-dashboard UI surfaces this
         as historical PnL across session restarts).
       - Wipe non-mock rows from `paper_fills` for that strategy.
       - Reset `paper_pnl_usd`, `paper_n_trades`, `paper_days_completed`,
         `last_paper_poll_ts`.
  2. Call `flint_bridge.poll_paper_fills` from epoch 0 via HTTP and
     reinsert every closed trade currently visible to Flint.
  3. Recompute `paper_days_completed` as the count of distinct UTC days
     spanned by the strategy's deployment (max(1, days since
     stage_entered_at)).
  4. Recompute `paper_sharpe` with the same conservative proxy the
     scheduler uses (`oos_sharpe * 0.9`).

Limitations. Flint only retains trades for the *current* session, so
true full-history is impossible when a session was restarted mid-run.
Step 1's baseline carry preserves whatever cumulative PnL the ledger
already had attributed to those legs.

Run from kubera/ root:

    cd /Users/sohan/Documents/kubera_dev/kubera
    python3.11 scripts/backfill_paper_fills_after_lock_fix.py [--dry-run]
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator.ledger import ledger  # noqa: E402
from orchestrator import flint_bridge  # noqa: E402


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _calendar_days_since(stage_entered_at: str | None) -> int:
    if not stage_entered_at:
        return 1
    try:
        s = datetime.fromisoformat(stage_entered_at.replace("Z", "+00:00"))
    except ValueError:
        return 1
    if s.tzinfo is None:
        s = s.replace(tzinfo=timezone.utc)
    delta = datetime.now(timezone.utc) - s
    return max(1, int(delta.total_seconds() // 86400) + 1)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true",
                   help="Print what would change; do not write to ledger.")
    p.add_argument("--api-base", default=os.environ.get("FLINT_API_BASE", "http://127.0.0.1:8000"))
    args = p.parse_args()

    with ledger() as conn:
        rows = conn.execute(
            "SELECT strategy_id, venue_paper_id, paper_pnl_usd, paper_pnl_baseline_usd, "
            "       paper_n_trades, paper_days_completed, last_paper_poll_ts, "
            "       stage_entered_at, oos_sharpe "
            "FROM strategies "
            "WHERE stage = 'paper_trading' AND venue_paper_id IS NOT NULL"
        ).fetchall()
        strats = [dict(r) for r in rows]

    print(f"Backfilling {len(strats)} paper_trading strategies via {args.api_base}")
    if not strats:
        return

    summary: list[tuple[str, int, float, int]] = []
    for s in strats:
        sid = s["strategy_id"]
        vpid = s["venue_paper_id"]
        prev_pnl = float(s["paper_pnl_usd"] or 0.0)
        baseline = float(s["paper_pnl_baseline_usd"] or 0.0)
        new_baseline = baseline + prev_pnl

        try:
            fills = flint_bridge.poll_paper_fills(
                vpid,
                datetime.fromtimestamp(0, tz=timezone.utc),
                api_base=args.api_base,
            )
        except Exception as e:
            print(f"  {sid:>22} {vpid:>10}  FAIL poll: {e}")
            continue

        n = len(fills)
        new_pnl = sum(f["pnl_contribution_usd"] for f in fills)
        days = _calendar_days_since(s["stage_entered_at"])
        new_cursor = max((f["filled_at"] for f in fills), default=None)
        sharpe_proxy = (s["oos_sharpe"] or 1.0) * 0.9 if n > 0 else None

        print(f"  {sid:>22} {vpid:>10}  fills={n:>3}  new_pnl={new_pnl:>+10.2f}  "
              f"baseline_carry={prev_pnl:>+8.2f}  days={days}")

        if args.dry_run:
            summary.append((sid, n, new_pnl, days))
            continue

        with ledger() as conn:
            conn.execute(
                "DELETE FROM paper_fills WHERE strategy_id = ? AND is_mock = 0",
                (sid,),
            )
            for f in fills:
                conn.execute(
                    "INSERT INTO paper_fills "
                    "(strategy_id, instrument, side, size, fill_price, filled_at, "
                    " pnl_contribution_usd, is_mock) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                    (sid, f["instrument"], f["side"], f["size"],
                     f["fill_price"], f["filled_at"], f["pnl_contribution_usd"]),
                )
            conn.execute(
                "UPDATE strategies "
                "SET paper_pnl_baseline_usd = ?, "
                "    paper_pnl_usd = ?, "
                "    paper_sharpe = ?, "
                "    paper_n_trades = ?, "
                "    paper_days_completed = ?, "
                "    last_paper_poll_ts = ? "
                "WHERE strategy_id = ?",
                (new_baseline, new_pnl, sharpe_proxy, n, days, new_cursor, sid),
            )
        summary.append((sid, n, new_pnl, days))

    print()
    print("Summary")
    total_fills = sum(x[1] for x in summary)
    total_pnl = sum(x[2] for x in summary)
    print(f"  strategies processed: {len(summary)}")
    print(f"  total fills inserted: {total_fills}")
    print(f"  total pnl reattributed: {total_pnl:+.2f}")
    if args.dry_run:
        print("  (DRY RUN — no writes performed)")


if __name__ == "__main__":
    main()
