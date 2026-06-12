from __future__ import annotations
"""
Orchestrator: the thin layer that coordinates agents.

Responsibilities (keep this list short):
1. Read pending work from the ledger
2. Enforce token budgets before dispatching an agent
3. Run mechanical validators before invoking LLM-based review
4. Record every state transition with reasoning
5. Enforce the human-signoff gate for paper→live promotion

Non-responsibilities (delegated, do not bloat this file):
- Signal generation logic → researcher agent
- Approval reasoning → qsd agent
- Backtesting → tech agent + Flint/QC bridges
- The agents themselves are invoked via Claude Code subagents; this file is the
  driver that reads their outputs and files them.
"""
import json
import uuid
from datetime import datetime, date
from pathlib import Path
from typing import Literal

from .ledger import ledger, init_ledger
from .validators import (
    validate_signal_structure,
    validate_strategy_structure,
    ValidationResult,
)

FIRM_ROOT = Path(__file__).parent.parent / "firm"


# ---------- ID generation ----------
def _gen_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


# ---------- Agent registration ----------
def register_agent(
    agent_id: str,
    role: Literal["researcher", "qsd", "tech", "qt", "risk"],
    daily_token_budget: int = 500_000,
    daily_signal_quota: int | None = None,
) -> None:
    """Register a new agent. Role determines which queue they pull from."""
    with ledger() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO agents
               (agent_id, role, created_at, daily_token_budget, daily_signal_quota)
               VALUES (?, ?, ?, ?, ?)""",
            (agent_id, role, _now(), daily_token_budget, daily_signal_quota),
        )


# ---------- Budget enforcement ----------
class BudgetExceeded(Exception):
    pass


def check_and_reserve_budget(agent_id: str, estimated_tokens: int) -> None:
    """
    Call BEFORE dispatching an agent. Raises if budget exceeded.
    Note: this is optimistic — actual usage is recorded after the call.
    """
    today = date.today().isoformat()
    with ledger() as conn:
        agent = conn.execute(
            "SELECT daily_token_budget, active FROM agents WHERE agent_id = ?",
            (agent_id,),
        ).fetchone()
        if not agent:
            raise ValueError(f"Unknown agent {agent_id}")
        if not agent["active"]:
            raise BudgetExceeded(f"Agent {agent_id} is deactivated")

        used = conn.execute(
            "SELECT COALESCE(tokens_used, 0) as used FROM token_usage WHERE agent_id = ? AND usage_date = ?",
            (agent_id, today),
        ).fetchone()
        used_today = used["used"] if used else 0

        if used_today + estimated_tokens > agent["daily_token_budget"]:
            raise BudgetExceeded(
                f"Agent {agent_id}: {used_today} + {estimated_tokens} > "
                f"{agent['daily_token_budget']} daily budget"
            )


def record_token_usage(agent_id: str, tokens: int) -> None:
    """Record actual token spend. Call after agent returns."""
    today = date.today().isoformat()
    with ledger() as conn:
        conn.execute(
            """INSERT INTO token_usage (agent_id, usage_date, tokens_used)
               VALUES (?, ?, ?)
               ON CONFLICT(agent_id, usage_date)
               DO UPDATE SET tokens_used = tokens_used + excluded.tokens_used""",
            (agent_id, today, tokens),
        )


# ---------- Signal quota enforcement ----------
def check_signal_quota(researcher_id: str) -> None:
    """Researchers have a daily signal quota to prevent spray-and-pray."""
    today_start = date.today().isoformat() + "T00:00:00Z"
    with ledger() as conn:
        agent = conn.execute(
            "SELECT daily_signal_quota FROM agents WHERE agent_id = ?",
            (researcher_id,),
        ).fetchone()
        if not agent or agent["daily_signal_quota"] is None:
            return  # no quota set
        submitted_today = conn.execute(
            "SELECT COUNT(*) as c FROM signals WHERE researcher_id = ? AND created_at >= ?",
            (researcher_id, today_start),
        ).fetchone()["c"]
        if submitted_today >= agent["daily_signal_quota"]:
            raise BudgetExceeded(
                f"Researcher {researcher_id}: already submitted {submitted_today} "
                f"of {agent['daily_signal_quota']} daily signal quota"
            )


# ---------- Signal submission ----------
def submit_signal(
    signal: dict,
    strategy_py_content: str | None = None,
    prelim_backtest_result: dict | None = None,
) -> tuple[bool, str, list[ValidationResult]]:
    """
    Researcher submits a signal. Runs mechanical validation immediately.
    Returns (accepted_for_qsd_review, signal_id, failures).

    Phase A-1 (2026-04-21) extends the signature with two optional kwargs:

      strategy_py_content    — the full text of a Flint Strategy class. If
                               provided, it's AST-validated via Flint's loader
                               and saved to firm/signals/<sig_id>/strategy.py.
                               The `signals.strategy_py_path` column is
                               populated so downstream tech + reviewer can
                               read it. Invalid code auto-rejects the signal.

      prelim_backtest_result — a dict output of bridge.run_backtest that the
                               researcher ran on their own strategy before
                               submitting (reproducibility proof). Saved to
                               firm/signals/<sig_id>/prelim_backtest.json and
                               referenced via `signals.prelim_backtest_path`.

    Legacy callers that pass only `signal` keep working — both new kwargs
    default to None and the downstream dispatch falls back to the template
    bridge. This is the additive path; A-4 removes the legacy branch.

    If mechanical validation fails, the signal is auto-rejected without
    QSD involvement — this is intentional; QSD time is too expensive for
    structural defects.
    """
    if "signal_id" not in signal:
        signal["signal_id"] = _gen_id("sig")
    if "created_at" not in signal:
        signal["created_at"] = _now()
    if "status" not in signal:
        signal["status"] = "submitted"

    signal_id = signal["signal_id"]
    researcher_id = signal["researcher_id"]

    check_signal_quota(researcher_id)

    # Write artifacts
    signal_dir = FIRM_ROOT / "signals" / signal_id
    signal_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = signal_dir / "signal.json"
    with open(artifact_path, "w") as f:
        json.dump(signal, f, indent=2)

    # Phase A-1: optional direct-code artifacts. Validate BEFORE the ledger
    # row lands so a tampered/invalid strategy.py is caught at the submission
    # boundary and surfaces as a clean structural rejection, not as a ledger
    # row with a dangling path.
    strategy_py_path: str | None = None
    prelim_backtest_path: str | None = None
    direct_code_validation_error: str | None = None

    if strategy_py_content is not None:
        try:
            # Import here to avoid a hard-import-time dep on Flint.
            from flint.strategy.loader import validate_strategy_code
            result = validate_strategy_code(strategy_py_content)
        except Exception as e:
            result = {"valid": False, "error": f"validator raised: {e}"}
        if not result.get("valid"):
            direct_code_validation_error = result.get("error", "unknown validation failure")
        else:
            strategy_py_path = str(signal_dir / "strategy.py")
            with open(strategy_py_path, "w") as f:
                f.write(strategy_py_content)

    if prelim_backtest_result is not None and strategy_py_path is not None:
        prelim_backtest_path = str(signal_dir / "prelim_backtest.json")
        with open(prelim_backtest_path, "w") as f:
            json.dump(prelim_backtest_result, f, indent=2, default=str)

    # Ledger entry — payload carries the full submission JSON so the drawer
    # renders hypothesis/universe/construction even after the on-disk
    # signal.json gets archived or wiped.
    with ledger() as conn:
        conn.execute(
            """INSERT INTO signals
               (signal_id, researcher_id, created_at, asset_class, artifact_path, status, tokens_used,
                strategy_py_path, prelim_backtest_path, payload, direct_code)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                signal_id,
                researcher_id,
                signal["created_at"],
                signal["asset_class"],
                str(artifact_path),
                "submitted",
                signal.get("cost_budget", {}).get("tokens_used", 0),
                strategy_py_path,
                prelim_backtest_path,
                json.dumps(signal),
                strategy_py_content,
            ),
        )
        conn.execute(
            """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("signal", signal_id, None, "submitted", researcher_id, _now(), "Initial submission"),
        )

    # Phase A-1: if caller offered direct-code but it failed AST validation,
    # reject immediately with a clear category. Researcher sees this in their
    # next session's rejection context.
    if direct_code_validation_error is not None:
        reject_signal(
            signal_id=signal_id,
            rejected_by="orchestrator_validator",
            stage="submission_structural",
            category="other",
            reasoning=(
                f"strategy_py failed Flint AST validation: {direct_code_validation_error}. "
                f"Only imports from the Flint whitelist (flint, numpy, math, statistics, collections, "
                f"dataclasses, typing, enum, abc, functools, itertools, operator) are allowed."
            ),
            suggested_fix="Review flint.strategy.loader.validate_strategy_code restrictions and resubmit.",
        )
        return False, signal_id, [ValidationResult(
            passed=False,
            category="other",
            message=direct_code_validation_error,
            suggested_fix="Review Flint loader restrictions.",
        )]

    # Mechanical validation — run now, don't wait for QSD
    passed, failures = validate_signal_structure(signal)
    if not passed:
        primary = failures[0]
        reject_signal(
            signal_id=signal_id,
            rejected_by="orchestrator_validator",
            stage="qsd_structural",
            category=primary.category,
            reasoning=primary.message,
            suggested_fix=primary.suggested_fix,
        )
        return False, signal_id, failures

    # Correlation pre-flight against current paper book (flint v1.4.x).
    # Stamp the signal's payload with what flint actually says, so QSD
    # can compare against payload.prior_art_check.correlation_to_existing_book_estimate.
    # Best-effort — never blocks the submission on infra.
    try:
        from .scheduler import (
            compute_correlation_to_paper_book,
            current_paper_book_markets,
            _market_from_signal_payload,
        )
        new_market = _market_from_signal_payload(signal)
        book_markets = current_paper_book_markets() if new_market else []
        cor = compute_correlation_to_paper_book(new_market, book_markets) if new_market else None
        if cor is not None:
            signal_with_cor = dict(signal)
            signal_with_cor["correlation_to_paper_book_computed"] = cor
            with ledger() as conn:
                conn.execute(
                    "UPDATE signals SET payload = ? WHERE signal_id = ?",
                    (json.dumps(signal_with_cor), signal_id),
                )
    except Exception:
        pass  # correlation pre-flight is advisory, never load-bearing

    # Advance to under_review (QSD queue)
    _transition_signal(signal_id, "submitted", "under_review", "orchestrator", "Passed structural validation")
    return True, signal_id, []


# ---------- Rejection ----------
def reject_signal(
    signal_id: str,
    rejected_by: str,
    stage: str,
    category: str,
    reasoning: str,
    suggested_fix: str | None = None,
    resubmission_allowed: bool = True,
) -> str:
    rejection_id = _gen_id("rej")
    with ledger() as conn:
        current = conn.execute(
            "SELECT status FROM signals WHERE signal_id = ?", (signal_id,)
        ).fetchone()
        if not current:
            raise ValueError(f"Signal {signal_id} not found")

        conn.execute(
            """INSERT INTO rejections
               (rejection_id, target_id, target_type, rejected_by, rejected_at, stage, category, reasoning, resubmission_allowed)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (rejection_id, signal_id, "signal", rejected_by, _now(), stage, category, reasoning, int(resubmission_allowed)),
        )
        conn.execute(
            "UPDATE signals SET status = 'rejected' WHERE signal_id = ?", (signal_id,)
        )
        conn.execute(
            """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning, metadata_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                "signal", signal_id, current["status"], "rejected", rejected_by, _now(),
                reasoning, json.dumps({"category": category, "suggested_fix": suggested_fix}),
            ),
        )

    # Move artifact to archive
    src = FIRM_ROOT / "signals" / signal_id
    dst = FIRM_ROOT / "archive" / signal_id
    if src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        # Write rejection alongside
        with open(dst / "rejection.json", "w") as f:
            json.dump({
                "rejection_id": rejection_id,
                "target_id": signal_id,
                "target_type": "signal",
                "rejected_by": rejected_by,
                "rejected_at": _now(),
                "stage": stage,
                "category": category,
                "reasoning": reasoning,
                "suggested_fix": suggested_fix,
                "resubmission_allowed": resubmission_allowed,
            }, f, indent=2)

    return rejection_id


def _transition_signal(signal_id: str, from_status: str, to_status: str, actor: str, reasoning: str) -> None:
    with ledger() as conn:
        conn.execute(
            "UPDATE signals SET status = ? WHERE signal_id = ? AND status = ?",
            (to_status, signal_id, from_status),
        )
        conn.execute(
            """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("signal", signal_id, from_status, to_status, actor, _now(), reasoning),
        )


# ---------- Queue readers (what work is pending?) ----------
def pending_qsd_review() -> list[dict]:
    """Signals awaiting QSD review (passed structural, need judgment)."""
    with ledger() as conn:
        rows = conn.execute(
            "SELECT * FROM signals WHERE status = 'under_review' ORDER BY created_at"
        ).fetchall()
        return [dict(r) for r in rows]


def pending_implementation() -> list[dict]:
    """QSD-approved signals awaiting Tech implementation."""
    with ledger() as conn:
        rows = conn.execute(
            "SELECT * FROM signals WHERE status = 'approved' ORDER BY created_at"
        ).fetchall()
        return [dict(r) for r in rows]


def pending_human_signoff() -> list[dict]:
    """Strategies that passed all agent gates and need human to promote to live."""
    with ledger() as conn:
        rows = conn.execute(
            "SELECT * FROM strategies WHERE stage = 'live_pending_signoff' ORDER BY created_at"
        ).fetchall()
        return [dict(r) for r in rows]


# ---------- Human signoff gate (non-negotiable) ----------
def human_approve_live(strategy_id: str, human_name: str, notes: str) -> None:
    """
    The ONLY way a strategy reaches 'live' stage. Must be called by a human,
    not an agent. The orchestrator cannot and will not bypass this gate.
    """
    with ledger() as conn:
        current = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", (strategy_id,)
        ).fetchone()
        if not current:
            raise ValueError(f"Strategy {strategy_id} not found")
        if current["stage"] != "live_pending_signoff":
            raise ValueError(
                f"Strategy {strategy_id} is in stage '{current['stage']}', "
                f"not 'live_pending_signoff'. Cannot promote."
            )
        conn.execute(
            """UPDATE strategies
               SET stage = 'live', human_signed_off_by = ?, human_signed_off_at = ?
               WHERE strategy_id = ?""",
            (human_name, _now(), strategy_id),
        )
        conn.execute(
            """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("strategy", strategy_id, "live_pending_signoff", "live", f"human:{human_name}", _now(), notes),
        )


if __name__ == "__main__":
    init_ledger()
    print("Orchestrator ready. Ledger initialized.")
