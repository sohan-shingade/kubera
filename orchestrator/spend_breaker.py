"""P0.7 — hard spend breaker (KUBERA_V2_DESIGN.md §7 THROUGHPUT, audit H5).

Alert-shaped protection doesn't stop a successful-loop bug (cf. the $47k
LangChain runaway, Nov 2025). This breaker is deterministic and runs in the
dispatch loop BEFORE any enqueue:

    if spend_today_usd > 15 or sessions_today > 25:
        touch(firm/HALT)            # halts dispatch system-wide
        alerts.alert('critical', ...)   # pages the operator

Daily aggregates are queried from the `sessions` table (cost_usd sum + count
for the current UTC day) rather than a separate counter — no new state to
drift out of sync with the source of truth. Limits come from
strategy_config.yaml (defaults 15 USD / 25 sessions).

FIRM_ROOT / HALT_FILE are module-level so tests can monkeypatch them to a
tmp_path. The real firm/HALT is a production path — never touched by tests.
"""
from __future__ import annotations

import importlib
from pathlib import Path

from orchestrator import _now
from orchestrator import alerts as _alerts
from orchestrator import strategy_config as _sc

ROOT = Path(__file__).resolve().parent.parent
FIRM_ROOT = ROOT / "firm"
HALT_FILE = FIRM_ROOT / "HALT"


def _today_prefix() -> str:
    # Sessions store started_at as UTC ISO-8601 (see orchestrator._now). The
    # date prefix YYYY-MM-DD selects "today" by string comparison.
    return _now()[:10]


def _today_aggregates() -> tuple[float, int]:
    """(spend_today_usd, sessions_today) from the sessions table for today.

    Resolve LEDGER_PATH at call time (mirrors ledger()/init_ledger) so a
    monkeypatched test path is honored.
    """
    _ledger_module = importlib.import_module("orchestrator.ledger")
    prefix = _today_prefix()
    with _ledger_module.ledger(_ledger_module.LEDGER_PATH) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0.0) AS spend, COUNT(*) AS n "
            "FROM sessions WHERE substr(started_at, 1, 10) = ?",
            (prefix,),
        ).fetchone()
    return float(row["spend"] or 0.0), int(row["n"] or 0)


def breaker_status() -> dict:
    """Snapshot of today's spend/session aggregates vs. the configured limits."""
    spend_today, sessions_today = _today_aggregates()
    spend_limit, sessions_limit = _sc.spend_breaker_limits()
    tripped = spend_today > spend_limit or sessions_today > sessions_limit
    return {
        "spend_today_usd": spend_today,
        "sessions_today": sessions_today,
        "spend_limit_usd": spend_limit,
        "sessions_limit": sessions_limit,
        "tripped": tripped,
        "halt_present": HALT_FILE.exists(),
    }


def _trip(spend_today: float, sessions_today: float,
          spend_limit: float, sessions_limit: int) -> None:
    """Touch HALT (halts dispatch system-wide) and page the operator."""
    FIRM_ROOT.mkdir(parents=True, exist_ok=True)
    HALT_FILE.touch()
    _alerts.alert(
        "critical",
        "Spend breaker tripped",
        f"Daily limit exceeded — spend_today=${spend_today:.2f} "
        f"(limit ${spend_limit:.2f}), sessions_today={sessions_today} "
        f"(limit {sessions_limit}). Touched {HALT_FILE}; dispatch halted "
        f"system-wide. Investigate before removing HALT.",
    )


def check_and_record(cost_usd: float) -> bool:
    """Deterministic pre-dispatch check. Adds the pending `cost_usd` of the
    session about to run to today's spend and trips if EITHER limit is exceeded
    (spend_today > limit OR sessions_today > limit). Returns True if tripped.

    Trip side effects: touch firm/HALT + a critical alert. Idempotent enough —
    HALT.touch() on an existing file is harmless; the existing HALT check in the
    scheduler stops the next tick regardless.
    """
    spend_today, sessions_today = _today_aggregates()
    spend_limit, sessions_limit = _sc.spend_breaker_limits()
    projected_spend = spend_today + float(cost_usd or 0.0)
    if projected_spend > spend_limit or sessions_today > sessions_limit:
        _trip(projected_spend, sessions_today, spend_limit, sessions_limit)
        return True
    return False


def queue_has_room(queue_name: str, depth: int, cap: int | None = None) -> bool:
    """Queue-depth cap (§7): a bug that floods a queue trips the cap, not the
    budget. Returns True if `depth` is under the cap (default 20). `queue_name`
    is accepted for call-site clarity / future per-queue caps."""
    if cap is None:
        cap = _sc.queue_depth_cap()
    return depth < cap


def should_block_dispatch() -> bool:
    """True if dispatch must be refused: HALT present (the breaker already
    tripped, or an operator paused), or the breaker is currently tripped on
    today's aggregates. The scheduler's existing HALT check is the primary
    gate; this is the breaker-aware equivalent for callers that want to ask
    explicitly before enqueueing."""
    if HALT_FILE.exists():
        return True
    return breaker_status()["tripped"]
