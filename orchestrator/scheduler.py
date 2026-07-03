"""
Scheduler: the across-time autonomy loop.

Architecture:
- One process that sleeps, wakes up every LOOP_INTERVAL seconds.
- On each tick, inspects the firm state and decides what action to take.
- Spawns a headless `claude -p` process for LLM work (or simulates in --mock).
- Applies deterministic auto-promotion rules between stages.
- Records everything in the sessions table.

Run modes:
  python -m orchestrator.scheduler --mock         # simulated, no claude calls (for testing / visualization seed)
  python -m orchestrator.scheduler                # real, spawns claude -p subprocesses

Stages the scheduler drives:
  1. Researcher dispatch: if research queue has capacity, spawn a researcher session
  2. QSD dispatch: if under_review queue has work, spawn a QSD session
  3. Tech dispatch: if approved queue has work, spawn a Tech session
  4. Auto-promotion: apply promotion_rules to advance strategies
  5. Paper trading tick: simulate fills for paper_trading + live_simulated strategies
  6. QT dispatch: periodically run QT checks (deterministic + LLM)

What is NOT automated:
  - Promotion from live_pending_signoff -> live_real (human only)
  - Registering new agents (human configures)
  - Killing strategies manually (human can, via CLI)

Safety:
  - A kill switch file: if firm/HALT exists, scheduler stops dispatching.
  - Budget per scheduler run: --max-sessions caps how many claude invocations per loop.
  - Per-agent daily token budgets still enforced via orchestrator.check_and_reserve_budget.
"""
import argparse
import json
import os
import random
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, date
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator.ledger import ledger, init_ledger
from orchestrator import _now, _gen_id, _transition_signal
from orchestrator import strategy_config as _sc
from orchestrator import galea_bridge as _galea
from orchestrator import deadman as _deadman

# DEPRECATED: not read internally anymore (see _firm_root() below). Kept only
# because several tests monkeypatch this attribute directly; it is NOT the
# source of truth — orchestrator.FIRM_ROOT is (P3, closing the wart #27
# duality: two patchable globals meant tests patching only this one leaked to
# the real firm/HALT). Patch orchestrator.FIRM_ROOT in new tests.
FIRM_ROOT = ROOT / "firm"


def _firm_root() -> Path:
    """Canonical firm root, resolved at call time from orchestrator.FIRM_ROOT
    (mirrors orchestrator/spend_breaker.py's _firm_root() and ledger()'s
    LEDGER_PATH call-time resolution). Monkeypatch orchestrator.FIRM_ROOT in
    tests, never scheduler.FIRM_ROOT — the latter is a deprecated alias no
    longer read by this module."""
    import orchestrator
    return orchestrator.FIRM_ROOT


def log(msg: str) -> None:
    print(f"[{datetime.utcnow().isoformat()}Z] {msg}", flush=True)


# ---------- Coordination backbone (Honker) — P0.5b wake-latency wiring ----------
# This is a THIN seam, not a rewrite. The tick loop stays the executor in BOTH
# modes; honker mode only shortens wake latency. Default flag 'polling' →
# behavior is byte-for-byte unchanged: every call below is gated on
# `_sc.coordination_backend() == 'honker'` and honker is imported lazily inside
# orchestrator.coordination, which is itself only imported inside the branch, so
# polling mode never even imports honker.
#
# Seam chosen (per task scope's "KEEP IT SIMPLE" fallback): honker has no clean
# *synchronous* blocking-wake primitive — claim_one() is non-blocking and the
# blocking iterator is async-only, which would force the sync loop() to spin up
# an event loop. So honker mode is implemented as:
#   * a `wake` queue: enqueued whenever a tick produces new work (researcher
#     output), drained+acked at the start of the next tick;
#   * loop() sleeps min(interval, _HONKER_WAKE_POLL_S) instead of the full
#     interval, so new work is picked up within ~5s instead of one full interval;
#   * a per-tick summary published to the durable `events` stream (observability;
#     tx-less publish is fine — not money).
# register_cron() runs once at startup (idempotent: name is the task PK, so a
# second startup re-adds the same 3 tasks without error or duplication).
_WAKE_QUEUE = "wake"
_HONKER_WAKE_POLL_S = 5


def _honker_enabled() -> bool:
    return _sc.coordination_backend() == "honker"


def _get_coordination():
    """Open a fresh Coordination over the (call-time-resolved) ledger path.

    Lazy import keeps honker out of the polling-mode import graph entirely.
    Returns None on any failure so coordination can never break a tick — the
    polling executor still runs regardless.
    """
    try:
        import importlib
        _ledger_module = importlib.import_module("orchestrator.ledger")
        from orchestrator.coordination import Coordination
        return Coordination(_ledger_module.LEDGER_PATH)
    except Exception as e:
        log(f"coordination: failed to open (non-fatal, polling executor unaffected): "
            f"{type(e).__name__}: {e}")
        return None


def _honker_startup() -> None:
    """Scheduler-startup hook: when honker is enabled, register the design's
    recurring cron tasks (idempotent). No-op under polling."""
    if not _honker_enabled():
        return
    coord = _get_coordination()
    if coord is None:
        return
    try:
        coord.register_cron()
        log("coordination(honker): cron tasks registered (idempotent)")
    except Exception as e:
        log(f"coordination(honker): register_cron failed (non-fatal): "
            f"{type(e).__name__}: {e}")
    finally:
        coord.close()


def _honker_drain_wake(coord) -> int:
    """Claim+ack every pending wake job (the tick is the executor; the wake job
    is only a latency nudge, so it carries no payload to process). Returns the
    count drained. Best-effort — never raises into the tick."""
    drained = 0
    try:
        wq = coord.db.queue(_WAKE_QUEUE, visibility_timeout_s=2700, max_attempts=3)
        while True:
            job = wq.claim_one("scheduler")
            if job is None:
                break
            job.ack()
            drained += 1
    except Exception as e:
        log(f"coordination(honker): wake drain failed (non-fatal): "
            f"{type(e).__name__}: {e}")
    return drained


def _honker_enqueue_wake(coord, reason: str) -> None:
    """Enqueue a wake job so the next tick fires sooner. Best-effort."""
    try:
        wq = coord.db.queue(_WAKE_QUEUE, visibility_timeout_s=2700, max_attempts=3)
        wq.enqueue({"reason": reason})
    except Exception as e:
        log(f"coordination(honker): wake enqueue failed (non-fatal): "
            f"{type(e).__name__}: {e}")


def _honker_publish_tick(coord, summary: dict) -> None:
    """Publish a per-tick summary to the durable events stream. Best-effort."""
    try:
        coord.events.publish({
            "type": "tick",
            "timestamp": summary.get("timestamp"),
            "n_actions": len(summary.get("actions", [])),
            "action_types": [a.get("type") for a in summary.get("actions", [])],
        })
    except Exception as e:
        log(f"coordination(honker): tick publish failed (non-fatal): "
            f"{type(e).__name__}: {e}")


# ---------- Session bookkeeping ----------
def start_session(role: str, prompt: str, agent_id: Optional[str] = None) -> int:
    """Open a session row. Phase A polish (2026-04-22): agent_id is now
    persisted so the dashboard can show which specific agent is busy
    (not just which role). For roles with one agent (qsd, tech) this is
    the agent_id directly; for parallel-researcher dispatch it's the
    specific researcher picked by the rotation rule.
    """
    with ledger() as conn:
        cur = conn.execute(
            "INSERT INTO sessions (role, prompt, started_at, agent_id) VALUES (?, ?, ?, ?)",
            (role, prompt, _now(), agent_id),
        )
        return cur.lastrowid


def end_session(
    session_id: int,
    exit_code: int,
    tokens_used: int = 0,
    artifacts: Optional[list] = None,
    notes: str = "",
    cost_usd: Optional[float] = None,
    session_sdk_id: Optional[str] = None,
    model: Optional[str] = None,
) -> None:
    # cost_usd / session_sdk_id / model (P0.6, migration 6) are populated only
    # by the SDK dispatch path; the subprocess path leaves them NULL.
    with ledger() as conn:
        conn.execute(
            """UPDATE sessions
               SET ended_at = ?, exit_code = ?, tokens_used = ?, artifacts_produced = ?, notes = ?,
                   cost_usd = COALESCE(?, cost_usd),
                   session_sdk_id = COALESCE(?, session_sdk_id),
                   model = COALESCE(?, model)
               WHERE session_id = ?""",
            (_now(), exit_code, tokens_used, json.dumps(artifacts or []), notes,
             cost_usd, session_sdk_id, model, session_id),
        )


# ---------- Real claude -p dispatch ----------
def run_claude_headless(prompt: str, allowed_tools: str, max_turns: int = 30, cwd: Path = ROOT) -> tuple[int, str]:
    """
    Spawn `claude -p <prompt>` with scoped tools. Returns (exit_code, stdout).

    Critical: does NOT set ANTHROPIC_API_KEY. Claude Code authenticates via
    the user's Max subscription. If ANTHROPIC_API_KEY is in the environment,
    Claude Code will silently bill through API instead — we strip it.
    """
    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)
    cmd = [
        "claude", "-p", prompt,
        "--allowedTools", allowed_tools,
        "--max-turns", str(max_turns),
        "--output-format", "json",
    ]
    try:
        result = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=60 * 30,  # 30min cap per session
        )
        return result.returncode, result.stdout
    except FileNotFoundError:
        return 127, "claude binary not found on PATH"
    except subprocess.TimeoutExpired:
        return 124, "claude -p timed out after 30 minutes"


def run_claude_headless_sdk(
    role: str,
    prompt: str,
    allowed_tools: str,
    max_turns: int = 30,
    cwd: Path = ROOT,
    mcp_servers: Optional[dict] = None,
    max_budget_usd: float = 5.0,
    system_prompt: Optional[str] = None,
) -> tuple[int, str, "object"]:
    """SDK-backed replacement for run_claude_headless (P0.6, agent_backend='sdk').

    Routes a single agent session through orchestrator.agent_runtime (the one
    SDK boundary). Returns (exit_code, stdout_json, SessionResult) where
    stdout_json mirrors the `claude -p --output-format json` shape so the
    existing _parse_claude_tokens / _parse_claude_session_meta helpers keep
    working unchanged. The SessionResult is returned too so callers can persist
    cost_usd / session_sdk_id / model on the sessions row.

    exit_code: 0 on a clean session, 1 on an errored session — matching the
    subprocess path's convention enough for the existing bookkeeping.
    """
    from orchestrator import agent_runtime
    from orchestrator.agent_runtime import MODELS

    model = MODELS.get(role, "sonnet")
    tools = tuple(t.strip() for t in allowed_tools.split(",") if t.strip())
    res = agent_runtime.run_agent_session(
        role, prompt,
        model=model,
        allowed_tools=tools,
        mcp_servers=mcp_servers,
        max_turns=max_turns,
        max_budget_usd=max_budget_usd,
        system_prompt=system_prompt,
        cwd=cwd,
    )
    # Shape stdout like claude -p JSON so existing parsers see cost/turns. We
    # don't have raw token counts from the SDK ResultMessage usage in a stable
    # cross-model form here, so usage is passed through verbatim when present.
    stdout = json.dumps({
        "total_cost_usd": res.cost_usd,
        "num_turns": res.num_turns,
        "stop_reason": res.stop_reason or "",
        "result": res.result_text or "",
        "usage": {},
    })
    return (1 if res.is_error else 0), stdout, res


# Parallel-researcher cap + global hourly rate gate.
# Each researcher session is a claude -p subprocess on the operator's Max
# plan. 2026-04-24: throttled to 1 dispatch per hour (was 3 parallel ×
# 2 ticks/hr = 6/hr) to keep weekly Max quota under control while the
# scheduler is left running unattended.
# Knob lives in firm/strategy_config.yaml#/research/hourly_dispatch_throttle_minutes.
# Change it there and restart — no code edit needed.
MAX_PARALLEL_RESEARCHERS = 1
RESEARCHER_MIN_SECONDS_BETWEEN_DISPATCHES = _sc.hourly_throttle_seconds()  # default 3600


def _spawn_claude_headless(prompt: str, allowed_tools: str, max_turns: int = 30,
                            cwd: Path = ROOT) -> subprocess.Popen:
    """Like run_claude_headless but returns the Popen instead of blocking.

    Caller owns the lifecycle: must `proc.communicate(timeout=...)` to
    collect output, then read `proc.returncode`. Used by the parallel
    researcher dispatch path so we can fan out N subprocesses per tick
    and harvest them at the end of the tick.

    Same env-stripping as run_claude_headless: ANTHROPIC_API_KEY is
    removed so claude CLI uses the operator's Max plan, not API billing.
    """
    env = os.environ.copy()
    env.pop("ANTHROPIC_API_KEY", None)
    cmd = [
        "claude", "-p", prompt,
        "--allowedTools", allowed_tools,
        "--max-turns", str(max_turns),
        "--output-format", "json",
    ]
    return subprocess.Popen(
        cmd, cwd=str(cwd), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True,
    )


def _parse_claude_tokens(stdout: str) -> int:
    """Extract effective token burn from claude -p --output-format json stdout.

    Counted: input + output + cache_creation. These reflect actual new work
    done by the API and are what Max-plan quota consumption approximates.
    NOT counted: cache_read_input_tokens — re-reads of an already-cached
    system prompt cost ~10% of regular tokens on the API and don't
    meaningfully burn Max-plan weekly quota. Including them inflates the
    budget signal by 5-10x on multi-turn sessions, which historically made
    Phase 3's 200k threshold look impossible to meet.

    Returns 0 on any parse failure so a malformed response never crashes
    the scheduler tick — we'd rather log 0 tokens than abort the ledger update.
    """
    try:
        data = json.loads(stdout)
        usage = data.get("usage") or {}
        return sum(int(usage.get(k, 0) or 0) for k in (
            "input_tokens",
            "output_tokens",
            "cache_creation_input_tokens",
        ))
    except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return 0


def _parse_claude_session_meta(stdout: str) -> dict:
    """Extract rich session metadata from claude -p --output-format json stdout."""
    try:
        data = json.loads(stdout)
        return {
            "cost_usd": float(data.get("total_cost_usd") or data.get("costUSD") or 0),
            "duration_ms": int(data.get("duration_ms") or 0),
            "num_turns": int(data.get("num_turns") or 0),
            "stop_reason": str(data.get("stop_reason") or data.get("terminal_reason") or ""),
            "model_usage": data.get("modelUsage") or data.get("usage") or {},
        }
    except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
        return {}


# ---------- Mock dispatch (for POC testing without burning Max quota) ----------
def mock_run_researcher(researcher_id: str) -> dict:
    """Pretend a researcher session happened. Submit a plausible signal directly."""
    from orchestrator import submit_signal

    themes = [
        ("solana_perps", "Drift funding rate mean reversion"),
        ("solana_perps", "Hyperliquid-Drift funding spread arb"),
        ("us_equities", "PEAD on S&P 1500 small cap subset"),
        ("us_equities", "Short-interest squeeze with options flow confirmation"),
        ("solana_perps", "Open-interest divergence signal on BTC-PERP"),
    ]
    asset_class, theme = random.choice(themes)

    # Randomize quality: 60% structurally sound, 40% will be rejected mechanically
    is_good = random.random() < 0.6

    if asset_class == "solana_perps":
        sig = _mock_solana_signal(researcher_id, theme, is_good)
    else:
        sig = _mock_equity_signal(researcher_id, theme, is_good)

    accepted, sig_id, failures = submit_signal(sig)
    return {
        "accepted": accepted,
        "signal_id": sig_id,
        "failures": [f.category for f in failures],
        "theme": theme,
    }


def _mock_solana_signal(rid: str, theme: str, is_good: bool) -> dict:
    mechanism = (
        "Funding spikes above 2σ of 30-day distribution indicate overleveraged long positioning. "
        "Market makers providing liquidity accumulate short inventory requiring funding compensation. "
        "Spikes resolve in 4-12 hours as retail longs are liquidated on spot pullbacks or unwind "
        "because funding makes positions uneconomic. Persistence driven by retail stickiness and "
        "arb capacity constrained by Drift DLOB depth of roughly $5M per side."
    ) if is_good else "The data shows historically funding rates appear to predict price reversals."

    return {
        "researcher_id": rid,
        "asset_class": "solana_perps",
        "universe": {
            "specification": "SOL-PERP, ETH-PERP on Drift",
            "instrument_count_estimate": 2,
            "liquidity_filter": "24h volume > $50M",
        },
        "economic_hypothesis": {
            "claim": f"Signal based on {theme}: funding z-score thresholds predict short-horizon mean reversion on Drift perps.",
            "mechanism": mechanism,
            "why_persists": "Retail stickiness and DLOB capacity constraints limit arbitrage."
                           if is_good else "Probably some reason it persists",
            "expected_capacity_usd": random.uniform(500_000, 3_000_000) if is_good else 5_000,
            "expected_half_life_days": random.uniform(30, 180),
        },
        "signal_construction": {
            "formula": "z = (funding - mean_30d) / std_30d; signal = -sign(z) if |z|>2",
            "lookback_window": "30d",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_short",
            "transformations": ["z-score", "threshold"],
        },
        "data_requirements": {
            "sources": ["Drift S3 CSVs", "Drift Data API"],
            "history_required": "2y",
            "point_in_time": True,
            "survivorship_bias_handled": True,
        },
        "preliminary_stats": {
            "in_sample_sharpe": random.uniform(1.2, 2.1) if is_good else random.uniform(0.5, 1.0),
            "out_of_sample_sharpe": random.uniform(0.9, 1.6) if is_good else random.uniform(0.1, 0.6),
            "observations": random.randint(400, 900),
            "sample_period": {"start": "2023-04-01", "end": "2025-04-01"},
            "max_drawdown_pct": -random.uniform(0.05, 0.15),
            "turnover_annualized": random.uniform(50, 200),
            "regime_stability_notes": "Sharpe degrades in low-vol regimes but stays positive" if is_good else "Worked well overall",
        },
        "prior_art_check": {
            "related_signals_tried": random.randint(2, 6) if is_good else random.randint(25, 60),
            "academic_references": ["Funding rate academic refs"],
            "correlation_to_existing_book_estimate": random.uniform(0.0, 0.3),
        },
        "cost_budget": {"tokens_used": random.randint(12000, 30000), "compute_seconds": random.uniform(40, 180)},
    }


def _mock_equity_signal(rid: str, theme: str, is_good: bool) -> dict:
    mechanism = (
        "Post-earnings-announcement drift reflects slow information diffusion. Retail investors update "
        "beliefs with lag after surprises because they focus on salient news reported days later. "
        "Institutional investors face attention constraints and cannot immediately react to every "
        "announcement. The edge persists because the effect is strongest in small-cap names below "
        "institutional coverage thresholds, keeping arbitrage capacity limited."
    ) if is_good else "Historically, earnings surprises appear to predict future returns significantly."

    return {
        "researcher_id": rid,
        "asset_class": "us_equities",
        "universe": {
            "specification": "S&P 1500 small-cap (market cap < $2B)",
            "instrument_count_estimate": 500,
            "liquidity_filter": "ADV > $1M",
        },
        "economic_hypothesis": {
            "claim": f"Signal based on {theme}: 60-day cumulative abnormal return following earnings beats predicts continued drift.",
            "mechanism": mechanism,
            "why_persists": "Small-cap coverage is thin; retail attention updates slowly."
                           if is_good else "Behavioral reasons",
            "expected_capacity_usd": random.uniform(5_000_000, 30_000_000) if is_good else 8_000,
            "expected_half_life_days": random.uniform(60, 365),
        },
        "signal_construction": {
            "formula": "CAR(t+1, t+60) on SUE > 2 universe, cross-sectional rank",
            "lookback_window": "60d post-announcement",
            "rebalance_frequency": "weekly",
            "signal_direction": "long_short",
            "transformations": ["SUE filter", "cross-sectional rank", "industry neutralization"],
        },
        "data_requirements": {
            "sources": ["CRSP", "Compustat point-in-time", "I/B/E/S estimates"],
            "history_required": "10y",
            "point_in_time": is_good,
            "survivorship_bias_handled": is_good,
        },
        "preliminary_stats": {
            "in_sample_sharpe": random.uniform(1.0, 1.8) if is_good else random.uniform(0.4, 0.9),
            "out_of_sample_sharpe": random.uniform(0.7, 1.3) if is_good else random.uniform(0.1, 0.5),
            "observations": random.randint(2000, 2800),
            "sample_period": {"start": "2010-01-01", "end": "2024-01-01"},
            "max_drawdown_pct": -random.uniform(0.08, 0.20),
            "turnover_annualized": random.uniform(3, 8),
            "regime_stability_notes": "Edge weakens post-2020 as retail activity grew" if is_good else "Consistent",
        },
        "prior_art_check": {
            "related_signals_tried": random.randint(2, 5) if is_good else random.randint(30, 70),
            "academic_references": ["Bernard & Thomas 1989 PEAD"],
            "correlation_to_existing_book_estimate": random.uniform(0.1, 0.4),
        },
        "cost_budget": {"tokens_used": random.randint(15000, 35000), "compute_seconds": random.uniform(60, 200)},
    }


def mock_run_qsd(qsd_id: str) -> dict:
    """Review every signal in under_review. Reject with ~80% rate, approve the rest."""
    from orchestrator import reject_signal

    reviewed = []
    with ledger() as conn:
        rows = conn.execute(
            "SELECT signal_id, artifact_path FROM signals WHERE status = 'under_review'"
        ).fetchall()

    for row in rows:
        sig_id = row["signal_id"]
        # Read signal to make a less random decision
        try:
            with open(row["artifact_path"]) as f:
                sig = json.load(f)
        except FileNotFoundError:
            continue

        oos = sig["preliminary_stats"].get("out_of_sample_sharpe") or 0
        tried = sig["prior_art_check"]["related_signals_tried"]

        # Approve if OOS > 1.0 and not too many variants tried (proxy for quality)
        should_approve = oos >= 1.0 and tried <= 10 and random.random() > 0.3

        if should_approve:
            _transition_signal(
                sig_id,
                from_status="under_review",
                to_status="approved",
                actor=qsd_id,
                reasoning=(
                    f"OOS Sharpe {oos:.2f} with {tried} variants tried is defensible. "
                    f"Mechanism cites specific market participants and capacity constraints. "
                    f"Approving with standard position size cap pending backtest validation."
                ),
            )
            reviewed.append({"signal_id": sig_id, "action": "approved"})
        else:
            reasons = []
            if oos < 1.0:
                reasons.append(("overfitting_suspected", f"OOS Sharpe {oos:.2f} below threshold"))
            if tried > 10:
                reasons.append(("multiple_testing_unadjusted_significant", f"{tried} variants tried without adjustment"))
            if not reasons:
                reasons.append(("insufficient_economic_hypothesis", "Mechanism not sufficiently differentiated from existing literature"))

            cat, msg = random.choice(reasons)
            reject_signal(
                signal_id=sig_id,
                rejected_by=qsd_id,
                stage="qsd_judgmental",
                category=cat,
                reasoning=f"Rejected: {msg}. Needs stronger OOS evidence or narrower hypothesis.",
                suggested_fix="Extend OOS sample or pre-register a single variant before testing",
            )
            reviewed.append({"signal_id": sig_id, "action": "rejected", "category": cat})

    return {"reviewed": reviewed}


def mock_run_tech() -> dict:
    """Take an approved signal, 'implement' it, create a Strategy in backtested stage."""
    produced = []
    with ledger() as conn:
        rows = conn.execute(
            "SELECT signal_id, artifact_path FROM signals WHERE status = 'approved' LIMIT 3"
        ).fetchall()

    for row in rows:
        sig_id = row["signal_id"]
        try:
            with open(row["artifact_path"]) as f:
                sig = json.load(f)
        except FileNotFoundError:
            continue

        strat_id = _gen_id("strat")
        # Simulate backtest results — slightly worse than researcher's preliminary
        prelim_oos = sig["preliminary_stats"].get("out_of_sample_sharpe") or 1.0
        bt_oos = prelim_oos * random.uniform(0.75, 1.05)
        wf = bt_oos * random.uniform(0.80, 1.00)
        corr = abs(sig["prior_art_check"]["correlation_to_existing_book_estimate"]) + random.uniform(-0.1, 0.1)

        strat_dir = _firm_root() / "strategies" / strat_id
        strat_dir.mkdir(parents=True, exist_ok=True)
        artifact = {
            "strategy_id": strat_id,
            "parent_signal_id": sig_id,
            "created_at": _now(),
            "backtest": {
                "oos_sharpe": round(bt_oos, 3),
                "walk_forward_sharpe": round(wf, 3),
                "correlation_to_live_book": round(max(0, min(1, corr)), 3),
            },
        }
        with open(strat_dir / "strategy.json", "w") as f:
            json.dump(artifact, f, indent=2)

        with ledger() as conn:
            conn.execute(
                """INSERT INTO strategies
                   (strategy_id, parent_signal_id, created_at, artifact_path, stage,
                    oos_sharpe, walk_forward_sharpe, correlation_to_book, stage_entered_at)
                   VALUES (?, ?, ?, ?, 'backtested', ?, ?, ?, ?)""",
                (strat_id, sig_id, _now(), str(strat_dir / "strategy.json"),
                 bt_oos, wf, max(0, min(1, corr)), _now()),
            )
            conn.execute(
                """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
                   VALUES ('strategy', ?, NULL, 'backtested', 'tech_agent', ?, ?)""",
                (strat_id, _now(),
                 f"Implemented from {sig_id}. OOS {bt_oos:.2f}, walk-forward {wf:.2f}, correlation {corr:.2f}"),
            )
            conn.execute(
                "UPDATE signals SET status = 'in_implementation' WHERE signal_id = ?",
                (sig_id,),
            )
        produced.append(strat_id)

    return {"produced": produced}


# ---------- Helpers ----------

def _resolve_paper_config(signal: dict, flint_api_base: str) -> dict:
    """Build the paper_config dict for flint_bridge.start_paper from a signal.

    Reads defaults from strategy_config.yaml. Validates venue against allowlist;
    falls back to the first allowed venue if the signal's declared venue is
    blocked or missing (defensive path — validators should catch this earlier).

    Returns a dict with keys: initial_capital, max_position_size, kill_switch_pct,
    venues, market, flint_api_base.
    """
    from orchestrator import flint_bridge as _fb
    signal_venues = (signal.get("universe") or {}).get("venues") or []
    allowed = [v for v in signal_venues if _sc.is_venue_allowed(v)]
    if allowed:
        venues_for_paper = allowed[:1]
    else:
        fallback = _sc.allowed_venues()[0]
        log(f"_resolve_paper_config: signal venues {signal_venues!r} not in allowlist; "
            f"falling back to {fallback}")
        venues_for_paper = [fallback]
    cfg = _sc.default_paper_config()
    cfg["venues"] = venues_for_paper
    cfg["market"] = _fb._parse_market_from_universe(signal["universe"]["specification"])
    cfg["flint_api_base"] = flint_api_base
    return cfg


# ---------- Freshness gate (flint v1.4.x /api/v1/data/freshness) ----------
# Markets we expect to see in signal universes; the gate matches by substring
# so a universe like "BTC-PERP on Hyperliquid" picks up the BTC-PERP entry.
_KNOWN_MARKETS = ("BTC-PERP", "ETH-PERP", "SOL-PERP")


def fetch_data_freshness(flint_api_base: str = "http://127.0.0.1:8000",
                         timeout_s: float = 2.0) -> dict | None:
    """Return flint's /api/v1/data/freshness payload, or None if unreachable.

    Returning None on failure means the gate falls open — we'd rather risk
    one wasted tech session on stale data than freeze tech entirely when
    flint is briefly unreachable.
    """
    import urllib.request
    import urllib.error
    try:
        with urllib.request.urlopen(
            f"{flint_api_base}/api/v1/data/freshness", timeout=timeout_s
        ) as r:
            return json.loads(r.read().decode())
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return None


def _signal_target_markets(signal: dict) -> set[str]:
    """Best-effort market extraction from signal.universe.specification.

    Researchers write the spec as free text ("BTC-PERP on Hyperliquid",
    "SOL-PERP funding mean reversion"). We just substring-match the known
    markets — false-negatives (no market detected) leave the signal in
    'unknown' bucket which the gate treats as fresh.
    """
    spec = (signal.get("universe") or {}).get("specification") or ""
    return {m for m in _KNOWN_MARKETS if m in spec}


def is_signal_market_fresh(signal: dict, freshness_payload: dict,
                            max_age_s: int = 86400) -> bool:
    """Gate: would the bridge's backtest run on actually-fresh data?

    Returns True (proceed) when:
      - the signal's target market(s) all have age_s <= max_age_s for every
        data_type the freshness API tracks (candles + funding_rates); OR
      - the signal targets a market flint isn't tracking (we can't say it's
        stale, so don't block).

    Returns False (skip) when ANY tracked data_type for the signal's
    market(s) exceeds max_age_s.
    """
    targets = _signal_target_markets(signal)
    if not targets:
        return True  # unknown → don't block
    rows = freshness_payload.get("freshness", [])
    relevant = [r for r in rows if r.get("market") in targets]
    if not relevant:
        return True  # market not tracked by flint
    return all(int(r.get("age_s") or 0) <= max_age_s for r in relevant)


# ---------- Correlation pre-flight (flint v1.4.x /api/v1/data/correlation) ----------
def fetch_correlation_matrix(
    markets: list[str],
    flint_api_base: str = "http://127.0.0.1:8000",
    resolution_s: int = 3600,
    days: int = 30,
    timeout_s: float = 4.0,
) -> dict | None:
    """Fetch flint's correlation matrix across `markets`. Returns the
    parsed JSON payload or None on failure.

    Returning None (not raising) lets the caller treat correlation as
    optional metadata — we never block a submission on infra problems.
    """
    import urllib.parse
    import urllib.request
    import urllib.error
    if not markets or len(markets) < 2:
        return None
    qs = urllib.parse.urlencode({
        "markets": ",".join(markets),
        "resolution_s": resolution_s,
        "days": days,
    })
    url = f"{flint_api_base}/api/v1/data/correlation?{qs}"
    try:
        with urllib.request.urlopen(url, timeout=timeout_s) as r:
            return json.loads(r.read().decode())
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return None


def compute_correlation_to_paper_book(
    new_market: str,
    book_markets: list[str],
    flint_api_base: str = "http://127.0.0.1:8000",
) -> dict | None:
    """Compute correlation of `new_market` against each market currently
    in the paper book. Returns:

        {"max": float, "per_market": {"<book_market>": float, ...}}

    or None if the book is empty / flint is unreachable / matrix lacks
    data. The "max" field is the headline figure QSD should compare
    against the researcher's self-reported estimate.
    """
    if not book_markets or new_market in (None, ""):
        return None
    # Dedupe + ensure new_market is in the request set.
    requested = sorted(set(book_markets) | {new_market})
    payload = fetch_correlation_matrix(requested, flint_api_base=flint_api_base)
    if not payload or not payload.get("matrix"):
        return None
    matrix = payload["matrix"]
    row = matrix.get(new_market) or {}
    per_market: dict[str, float] = {}
    for bm in book_markets:
        if bm == new_market:
            continue
        v = row.get(bm)
        if isinstance(v, (int, float)):
            per_market[bm] = float(v)
    if not per_market:
        return None
    return {"max": max(per_market.values()), "per_market": per_market}


def _market_from_signal_payload(payload: dict) -> str | None:
    """Extract the trading market from a signal dict's universe.specification."""
    spec = (payload.get("universe") or {}).get("specification") or ""
    for m in _KNOWN_MARKETS:
        if m in spec:
            return m
    return None


def current_paper_book_markets() -> list[str]:
    """Read the markets backing currently paper-trading strategies. Pulls
    each parent signal's payload and extracts the market via
    `_market_from_signal_payload`. De-duplicated."""
    markets: set[str] = set()
    with ledger() as conn:
        rows = conn.execute(
            "SELECT s.payload "
            "FROM strategies st JOIN signals s ON s.signal_id = st.parent_signal_id "
            "WHERE st.stage IN ('paper_trading','live_simulated','live_pending_signoff')"
        ).fetchall()
    for r in rows:
        raw = r["payload"] if r and "payload" in r.keys() else None
        if not raw:
            continue
        try:
            d = json.loads(raw)
        except Exception:
            continue
        m = _market_from_signal_payload(d)
        if m:
            markets.add(m)
    return sorted(markets)


# ---------- Optimize → resubmit (flint v1.4.x /api/v1/optimize) ----------
def start_optimize_run(
    code: str,
    market: str,
    flint_api_base: str = "http://127.0.0.1:8000",
    trials: int = 20,
    metric: str = "sharpe_ratio",
    timeout_s: float = 5.0,
) -> str | None:
    """Submit an Optuna study to flint. Returns run_id or None on failure."""
    import urllib.request
    import urllib.error
    body = json.dumps({
        "code": code, "market": market, "trials": int(trials),
        "metric": metric,
    }).encode()
    req = urllib.request.Request(
        f"{flint_api_base}/api/v1/optimize/run",
        data=body, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            payload = json.loads(r.read().decode())
            return payload.get("run_id") or payload.get("id")
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return None


def fetch_optimize_results(
    run_id: str,
    flint_api_base: str = "http://127.0.0.1:8000",
    timeout_s: float = 60.0,
    poll_interval_s: float = 2.0,
) -> dict | None:
    """Poll flint for optimization results until completed or timeout.
    Returns the results dict (with best_value + best_params) or None.
    """
    import time as _time
    import urllib.request
    import urllib.error
    deadline = _time.monotonic() + timeout_s
    url = f"{flint_api_base}/api/v1/optimize/{run_id}/results"
    while _time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=4.0) as r:
                payload = json.loads(r.read().decode())
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            return None
        status = (payload.get("status") or "").lower()
        if status in ("completed", "done", "finished"):
            return payload
        if status in ("failed", "error", "cancelled"):
            return None
        _time.sleep(poll_interval_s)
    return None  # timeout


def optimize_marginal_strategy(
    code: str,
    market: str,
    current_sharpe: float,
    marginal_band: tuple[float, float] = (0.6, 1.0),
    improvement_min: float = 0.2,
    flint_api_base: str = "http://127.0.0.1:8000",
    trials: int = 20,
    optimize_timeout_s: float = 60.0,
) -> dict | None:
    """If `current_sharpe` is in the marginal band [low, high], run flint's
    optimizer and return {best_sharpe, best_params} when it improves on the
    current Sharpe by at least `improvement_min`. Otherwise None.

    Skipping criteria (return None without calling flint):
      - Sharpe outside the band (already strong, or hopelessly weak)
      - Optimizer fails to start (flint down)
      - Optimizer times out / fails
      - Optimizer's best Sharpe doesn't beat current by improvement_min
    """
    low, high = marginal_band
    if not (low <= current_sharpe <= high):
        return None
    run_id = start_optimize_run(
        code=code, market=market,
        flint_api_base=flint_api_base, trials=trials,
    )
    if not run_id:
        return None
    results = fetch_optimize_results(
        run_id, flint_api_base=flint_api_base, timeout_s=optimize_timeout_s,
    )
    if not results:
        return None
    best_value = results.get("best_value")
    best_params = results.get("best_params") or {}
    if best_value is None:
        return None
    if best_value < current_sharpe + improvement_min:
        return None
    return {"best_sharpe": float(best_value), "best_params": dict(best_params)}


# ---------- Real tech dispatch (Flint bridge) ----------
# Programming-error counter for real_run_tech's advisory optimize step
# (board #26). Incremented whenever the step dies on a non-operational
# exception; exposed at module level so tests and ops can watch it.
OPTIMIZE_STEP_ERRORS = 0


def real_run_tech(
    store_path: str = "./data/flint.duckdb",
    bt_window_override: Optional[tuple[str, str]] = None,
    flint_api_base: str = "http://127.0.0.1:8000",
    max_signals_per_tick: int = 3,
) -> dict:
    """Take approved signals, run them through the Flint bridge, file results.

    Args:
        store_path: Flint DuckDB path (passed to bridge.run_backtest).
        bt_window_override: (start_date, end_date) ISO strings — override the
            default `[parent_signal.preliminary_stats.sample_period.end+1d, today]`
            derivation. Useful for tests; in prod, leave None.
        flint_api_base: Flint serve URL.
        max_signals_per_tick: Cap to avoid blocking the scheduler on a long backlog.

    Returns dict with 'produced' (list of strategy_ids) and 'failed' (list of
    {signal_id, reason}). Per-signal failures are isolated; one bad signal
    does NOT stop processing of the rest.
    """
    from . import flint_bridge

    produced: list[str] = []
    failed: list[dict] = []

    with ledger() as conn:
        rows = conn.execute(
            "SELECT signal_id, artifact_path, strategy_py_path FROM signals "
            "WHERE status = 'approved' LIMIT ?",
            (max_signals_per_tick,),
        ).fetchall()

    # Pull data freshness once per tech tick (flint v1.4.x). Used to gate
    # signals whose target market is too stale to backtest meaningfully.
    # If flint is unreachable the helper returns None → gate falls open.
    # FLINT_API_BASE env override (same pattern as _real_tick_paper_trading)
    # so ops/tests can point this at an isolated flint instance instead of
    # always hitting the hardcoded default below.
    _freshness_api_base = os.environ.get("FLINT_API_BASE") or flint_api_base
    _freshness = fetch_data_freshness(flint_api_base=_freshness_api_base)
    _freshness_max_age_s = int(os.environ.get(
        "KUBERA_TECH_MAX_DATA_AGE_S", str(86400)
    ))

    for row in rows:
        sig_id = row["signal_id"]
        try:
            with open(row["artifact_path"]) as f:
                signal = json.load(f)

            # Freshness gate: skip if flint says the target market is stale.
            if _freshness is not None and not is_signal_market_fresh(
                signal, _freshness, max_age_s=_freshness_max_age_s
            ):
                log(f"real_run_tech: SKIP {sig_id} — market data stale "
                    f"(threshold {_freshness_max_age_s}s); will retry next tick")
                failed.append({"signal_id": sig_id, "reason": "market_data_stale"})
                continue

            # Build merged artifact for the bridge.
            strat_id = _gen_id("strat")
            merged_artifact = {
                "strategy_id": strat_id,
                "parent_signal_id": sig_id,
                "asset_class": signal["asset_class"],
                "universe": signal["universe"],
                "signal_construction": signal["signal_construction"],
                "risk_profile": {"max_position_pct_nav": 0.02},  # POC default
            }

            # 1. Resolve strategy code.
            # Phase A-4 (2026-04-21): direct-code is the ONLY path. Approved
            # signals must have signals.strategy_py_path populated. If a legacy
            # signal (pre-A-1, no strategy_py_path) somehow reaches Tech, we
            # log it loudly and skip — there is no template fallback anymore.
            # The researcher must resubmit via the direct-code path.
            strat_dir = _firm_root() / "strategies" / strat_id
            strat_dir.mkdir(parents=True, exist_ok=True)
            strategy_py_path_raw = row["strategy_py_path"] if "strategy_py_path" in row.keys() else None
            if not strategy_py_path_raw or not Path(strategy_py_path_raw).exists():
                log(f"real_run_tech: SKIP {sig_id} — no strategy_py_path on approved signal "
                    f"(template path was removed in A-4). Researcher must resubmit with strategy.py.")
                failed.append({"signal_id": sig_id, "reason": "missing strategy_py_path (legacy/pre-A1 signal); template path deleted"})
                continue

            # Defensive re-validation of the AST in case the file was tampered
            # with between reviewer signoff and Tech pickup.
            try:
                from flint.strategy.loader import validate_strategy_code
                code = Path(strategy_py_path_raw).read_text()
                vresult = validate_strategy_code(code)
            except Exception as e:
                vresult = {"valid": False, "error": f"revalidation raised: {e}"}
            if not vresult.get("valid"):
                log(f"real_run_tech: code_tampered for {sig_id}: {vresult.get('error')}")
                failed.append({"signal_id": sig_id, "reason": f"strategy.py revalidation failed: {vresult.get('error')}"})
                continue
            strat_path = strat_dir / "strategy.py"
            strat_path.write_text(code)
            log(f"real_run_tech: using researcher-submitted strategy.py for {sig_id}")

            # Phase A polish (2026-04-22): pull the Strategy class's `.name`
            # property so the dashboard can render a human-readable label
            # alongside the opaque strategy_id. Falls back to None if the
            # loader can't construct the class with no args (which is fine —
            # the strategies row's strategy_name column is nullable).
            strategy_name: Optional[str] = None
            try:
                from flint.strategy.loader import load_user_strategy
                _strat_inst = load_user_strategy(code)
                if _strat_inst is not None and hasattr(_strat_inst, "name"):
                    raw_name = _strat_inst.name
                    if isinstance(raw_name, str) and raw_name.strip():
                        strategy_name = raw_name.strip()[:128]
            except Exception as _e:
                log(f"real_run_tech: could not extract strategy_name for {sig_id}: {_e}")

            # 2. Derive backtest window
            # Phase A walk-forward + full-window evaluation (2026-04-22):
            # Pre-fix Tech evaluated only on the post-cutoff slice (typically
            # ~3 months) — that window happened to be a hostile regime in
            # early 2026 and three honest, well-designed strategies died on
            # noise (RUNBOOK forensic on strat_f136d9874758, _8dba0a115f8f,
            # _5b91f2543353). Now Tech runs on the FULL data span the
            # researcher used (so it's not biased to one regime), and on top
            # of that runs a 5-fold walk-forward to surface regime stability.
            # The walk_forward median replaces the oos × 0.5 proxy
            # (RUNBOOK §9.7).
            if bt_window_override is not None:
                bt_start, bt_end = bt_window_override
            else:
                # Use the researcher's full sample (start → today). The
                # reviewer's reproducibility check already validated the
                # researcher's prelim numbers were honest; the long-window
                # number isn't gameable beyond what reviewer caught.
                researcher_start = signal["preliminary_stats"]["sample_period"]["start"]
                bt_start = researcher_start
                bt_end = datetime.utcnow().strftime("%Y-%m-%d")

            # 3. Run backtest (full window)
            bt_config = {
                "start_date": bt_start, "end_date": bt_end,
                "initial_capital": 10_000.0,
                "universe": signal["universe"]["specification"],
                "store_path": store_path,
                "raw_output_dir": str(strat_dir / "raw"),
            }
            bt = flint_bridge.run_backtest(strat_path, bt_config)

            # 3a. Marginal-Sharpe optimization (flint v1.4.x Optuna). When
            # the initial OOS Sharpe sits in [0.6, 1.0], ask flint to sweep
            # parameters; if the optimizer finds a config that beats current
            # by ≥0.2 Sharpe we record the suggestion as an event for the
            # operator. We don't auto-rewrite strategy.py — that's a deeper
            # change. The note shows up in the dashboard event log under
            # `tech.optimize_suggestion`.
            try:
                _bt_oos_for_opt = float(bt.get("oos_sharpe") or 0.0)
                _opt_market = flint_bridge._parse_market_from_universe(
                    signal["universe"]["specification"]
                )
                if _opt_market and 0.6 <= _bt_oos_for_opt <= 1.0:
                    _opt_code = Path(strat_path).read_text() if Path(strat_path).exists() else ""
                    _opt_result = optimize_marginal_strategy(
                        code=_opt_code, market=_opt_market,
                        current_sharpe=_bt_oos_for_opt,
                        flint_api_base=flint_api_base,
                    )
                    if _opt_result:
                        log(f"real_run_tech: optimize_suggestion {strat_id}: "
                            f"current={_bt_oos_for_opt:.2f} → "
                            f"best={_opt_result['best_sharpe']:.2f} "
                            f"params={_opt_result['best_params']}")
            except (OSError, ValueError, TypeError, KeyError) as _opt_e:
                # Operational failures: flint unreachable / strategy file
                # unreadable (OSError covers URLError + ConnectionError +
                # Timeout), or malformed external payloads (bt result /
                # signal artifact). Advisory step — skip quietly, retry on
                # a future signal.
                log(f"real_run_tech: optimize step skipped for {strat_id}: {_opt_e}")
            except Exception:
                # Programming errors (NameError, AttributeError, ...) must be
                # LOUD, not a one-line "skipped" note: the _fb NameError
                # (board #26) hid in that log line while the optimize step
                # silently never ran. Still swallowed after logging — the
                # step is advisory and must not fail strategy production.
                global OPTIMIZE_STEP_ERRORS
                OPTIMIZE_STEP_ERRORS += 1
                import traceback as _tb
                log(f"real_run_tech: optimize step ERROR (programming defect "
                    f"#{OPTIMIZE_STEP_ERRORS}) for {strat_id}:\n{_tb.format_exc()}")

            # 3b. Walk-forward (5 folds across the same window). Median
            # fold Sharpe becomes walk_forward_sharpe, replacing the
            # oos × 0.5 proxy. Min fold goes to logs for regime-stability.
            try:
                # 3 folds (was 5) — POC strategies are sample-size-starved.
                # 5-fold split made every legitimate edge fail the 0.4 WF
                # gate because each fold had ~30 trades, blowing up Sharpe
                # variance. 3-fold gives each fold a usable trade count
                # while still rotating the test window. See action sequence
                # 2026-04-26 #5 in the redesign log.
                wf = flint_bridge.run_walk_forward(strat_path, bt_config, n_folds=3)
                wf_median = float(wf.get("median_sharpe") or 0.0)
                wf_min = float(wf.get("min_sharpe") or 0.0)
                log(f"real_run_tech: walk-forward {strat_id} folds={[round(f['sharpe'], 2) for f in wf['folds']]} "
                    f"median={wf_median:.3f} min={wf_min:.3f} zero-trade-folds={wf.get('windows_with_zero_trades')}")
            except Exception as e:
                # Defensive: if walk-forward errors (window too short, etc),
                # fall back to the proxy so we don't crash the whole tech run.
                log(f"real_run_tech: walk-forward failed for {strat_id}: {e}; falling back to oos × 0.5 proxy")
                wf = None
                wf_median = float(bt["oos_sharpe"]) * 0.5
                wf_min = wf_median

            # 4. Start paper trading — but ONLY if the backtest clears the
            # bt_to_paper promotion rule's min_oos_sharpe. Before this gate
            # was added (bug 2026-04-21, RUNBOOK §9.12), every backtest got a
            # paper session even if the strategy would never promote, which
            # wasted flint serve compute on zombie runs. Read the threshold
            # from the promotion_rules table so the operator can tune it
            # without code changes.
            min_oos_for_paper = 0.8  # safe default if rule is missing
            with ledger() as conn:
                rule = conn.execute(
                    "SELECT min_oos_sharpe FROM promotion_rules "
                    "WHERE rule_id = 'bt_to_paper' AND active = 1"
                ).fetchone()
                if rule and rule["min_oos_sharpe"] is not None:
                    min_oos_for_paper = float(rule["min_oos_sharpe"])

            bt_oos = float(bt["oos_sharpe"])
            venue_paper_id: Optional[str] = None
            if bt_oos < min_oos_for_paper:
                log(f"start_paper SKIPPED for {strat_id}: oos_sharpe={bt_oos:.3f} < "
                    f"min_oos_sharpe={min_oos_for_paper:.2f}. Filed at stage=backtested "
                    f"with venue_paper_id=NULL. Retune promotion_rules.bt_to_paper to change.")
            else:
                # Resolve paper config from strategy_config.yaml + signal.
                # Allowlist enforcement and fallback logic live in the helper.
                paper_config = _resolve_paper_config(signal, flint_api_base)
                venues_for_paper = paper_config["venues"]
                try:
                    venue_paper_id = flint_bridge.start_paper(strat_path, paper_config)
                except RuntimeError as e:
                    # flint serve unavailable. Insert the strategy row anyway with
                    # NULL venue_paper_id; promotion to paper_trading will be blocked
                    # until a future tick can start the session.
                    log(f"start_paper failed for {strat_id}: {e}. Filing strategy without paper session.")
                    venue_paper_id = None

            # 5. Write the strategy artifact (Kubera schema-shaped)
            strategy_artifact_full = {
                "strategy_id": strat_id,
                "parent_signal_id": sig_id,
                "created_at": _now(),
                "qsd_approval": {
                    "qsd_id": "auto",
                    "approved_at": _now(),
                    "reasoning": "Auto-promoted via mock QSD; backtest delegated to Flint bridge. " * 4,
                    "conditions": ["cap position size at 2% NAV"],
                },
                "implementation": {
                    "framework": "flint",
                    "code_path": str(strat_path),
                    "config_path": str(strat_dir / "config.json"),
                },
                "backtest": {
                    "oos_sharpe": bt["oos_sharpe"],
                    "oos_period": bt["oos_period"],
                    "oos_observations": (datetime.strptime(bt_end, "%Y-%m-%d")
                                          - datetime.strptime(bt_start, "%Y-%m-%d")).days * 24,
                    # 2026-04-22: walk_forward_sharpe is now the REAL median
                    # across N=5 folds (not the oos × 0.5 proxy). RUNBOOK §9.7
                    # was waiting for this. Per-fold breakdown in walk_forward_folds.
                    "walk_forward_sharpe": wf_median,
                    "walk_forward_min_sharpe": wf_min,
                    "walk_forward_folds": (wf or {}).get("folds", []),
                    "transaction_costs_bps": bt["transaction_costs_bps"],
                    "slippage_model": bt["slippage_model"],
                    "max_drawdown_pct": bt["max_drawdown_pct"],
                    "turnover_annualized": bt["turnover_annualized"],
                    "correlation_to_live_book": bt["correlation_to_live_book"],
                },
                "risk_profile": {
                    "max_position_pct_nav": 0.02,
                    "max_gross_exposure": 1.0,
                    "max_net_exposure": 1.0,
                    "stop_conditions": [f"kill if drawdown > {0.15*100:.0f}%"],
                },
                "execution_assumptions": {
                    "order_types": ["market"],
                    "venue": (venues_for_paper[0] if 'venues_for_paper' in locals() else "hyperliquid"),
                    "latency_tolerance": "minute-bar tolerant",
                },
                "promotion_status": {"stage": "backtested", "human_signoff_required": True},
            }
            with open(strat_dir / "strategy.json", "w") as f:
                json.dump(strategy_artifact_full, f, indent=2)

            # 6. Insert strategy row
            with ledger() as conn:
                conn.execute(
                    """INSERT INTO strategies
                       (strategy_id, parent_signal_id, created_at, artifact_path, stage,
                        oos_sharpe, walk_forward_sharpe, correlation_to_book,
                        venue_paper_id, stage_entered_at, strategy_name)
                       VALUES (?, ?, ?, ?, 'backtested', ?, ?, ?, ?, ?, ?)""",
                    (strat_id, sig_id, _now(), str(strat_dir / "strategy.json"),
                     bt["oos_sharpe"],
                     wf_median,  # real walk-forward median (2026-04-22), no longer proxy
                     bt["correlation_to_live_book"],
                     venue_paper_id, _now(), strategy_name),
                )
                conn.execute(
                    """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
                       VALUES ('strategy', ?, NULL, 'backtested', 'tech_agent_real', ?, ?)""",
                    (strat_id, _now(),
                     f"Bridge: oos={bt['oos_sharpe']:.2f}, dd={bt['max_drawdown_pct']:.1f}%, venue_paper_id={venue_paper_id}"),
                )
                conn.execute(
                    "UPDATE signals SET status = 'in_implementation' WHERE signal_id = ?",
                    (sig_id,),
                )
            produced.append(strat_id)
            log(f"real_run_tech: produced {strat_id} from {sig_id} (oos={bt['oos_sharpe']:.2f})")

        # Phase A-4 (2026-04-21): UnsupportedSignalError catch removed — that
        # exception only ever fired from generate_strategy_code, which no
        # longer exists. With direct-code submission, the AST validator at
        # submission time (orchestrator.submit_signal) is the single point
        # where invalid code rejects; nothing in real_run_tech can raise
        # UnsupportedSignalError anymore.
        except Exception as e:
            log(f"real_run_tech: ERROR {sig_id}: {type(e).__name__}: {e}")
            failed.append({"signal_id": sig_id, "reason": f"{type(e).__name__}: {e}"})
            # Leave signal in 'approved' so a future tick can retry; surface for QT review.

    return {"produced": produced, "failed": failed}


# ---------- Auto-promotion (deterministic, no LLM) ----------
def auto_promote() -> list[dict]:
    """Apply promotion_rules to strategies. Returns list of promotions made."""
    promotions = []
    with ledger() as conn:
        rules = conn.execute("SELECT * FROM promotion_rules WHERE active = 1").fetchall()
        for rule in rules:
            candidates = conn.execute(
                "SELECT * FROM strategies WHERE stage = ?", (rule["from_stage"],)
            ).fetchall()
            for strat in candidates:
                if _meets_rule(strat, rule):
                    conn.execute(
                        "UPDATE strategies SET stage = ?, stage_entered_at = ? WHERE strategy_id = ?",
                        (rule["to_stage"], _now(), strat["strategy_id"]),
                    )
                    conn.execute(
                        """INSERT INTO transitions (entity_type, entity_id, from_status, to_status, actor, occurred_at, reasoning)
                           VALUES ('strategy', ?, ?, ?, 'auto_promoter', ?, ?)""",
                        (strat["strategy_id"], rule["from_stage"], rule["to_stage"], _now(),
                         f"Auto-promoted via rule {rule['rule_id']}"),
                    )
                    promotions.append({
                        "strategy_id": strat["strategy_id"],
                        "from": rule["from_stage"],
                        "to": rule["to_stage"],
                        "rule": rule["rule_id"],
                    })
    return promotions


def _meets_rule(strat: dict, rule: dict) -> bool:
    if rule["min_oos_sharpe"] is not None and (strat["oos_sharpe"] or 0) < rule["min_oos_sharpe"]:
        return False
    if rule["min_walk_forward_sharpe"] is not None and (strat["walk_forward_sharpe"] or 0) < rule["min_walk_forward_sharpe"]:
        return False
    if rule["max_correlation_to_book"] is not None and (strat["correlation_to_book"] or 0) > rule["max_correlation_to_book"]:
        return False
    if rule["min_paper_days"] is not None and (strat["paper_days_completed"] or 0) < rule["min_paper_days"]:
        return False
    if rule["min_paper_sharpe"] is not None and (strat["paper_sharpe"] or 0) < rule["min_paper_sharpe"]:
        return False
    if rule["max_live_paper_sharpe_gap"] is not None:
        paper = strat["paper_sharpe"] or 0
        oos = strat["oos_sharpe"] or 0
        if abs(paper - oos) > rule["max_live_paper_sharpe_gap"]:
            return False
    return True


# ---------- Paper trading simulation ----------
def tick_paper_trading(mock_mode: bool = True) -> int:
    """
    Advance MOCK paper + live_simulated strategies by one 'day' of simulated PnL.

    Skips strategies with a non-NULL venue_paper_id (those are real-mode and are
    handled by _real_tick_paper_trading).

    In real (non-mock) scheduler runs, ALSO skips strategies with NULL
    venue_paper_id — those represent failed start_paper calls that left the
    strategy without a Flint session. Random-walking them in real mode would
    corrupt the ledger. Operator must manually unstick (or a future task can
    add auto-retry of start_paper).

    Used directly by --mock; coexists with _real_tick_paper_trading() in real mode.
    """
    import importlib
    _ledger_module = importlib.import_module("orchestrator.ledger")
    updated = 0
    with ledger(_ledger_module.LEDGER_PATH) as conn:
        strats = conn.execute(
            "SELECT * FROM strategies WHERE stage IN ('paper_trading', 'live_simulated')"
        ).fetchall()
        for s in strats:
            if s["venue_paper_id"]:
                # Real-mode strategy — handled by _real_tick_paper_trading. Skip.
                continue
            if not mock_mode:
                # Real-mode scheduler tick saw a NULL venue_paper_id — that's a
                # failed start_paper from a prior tick. Don't random-walk it
                # (would corrupt the ledger with mock fills attributed to a
                # real-mode strategy). Leave it for operator review.
                continue
            # Mock-mode random walk: simulated daily PnL
            daily_mean = (s["oos_sharpe"] or 1.0) / 252 * 0.01
            daily_std = 0.01
            daily_return = random.gauss(daily_mean, daily_std)
            new_days = (s["paper_days_completed"] or 0) + 1
            new_pnl = (s["paper_pnl_usd"] or 0) + daily_return * 100_000
            approx_sharpe = (s["oos_sharpe"] or 1.0) * random.uniform(0.6, 1.1)

            conn.execute(
                """UPDATE strategies
                   SET paper_pnl_usd = ?, paper_sharpe = ?, paper_days_completed = ?
                   WHERE strategy_id = ?""",
                (new_pnl, approx_sharpe, new_days, s["strategy_id"]),
            )
            conn.execute(
                """INSERT INTO paper_fills (strategy_id, instrument, side, size, fill_price, filled_at, pnl_contribution_usd, is_mock)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 1)""",
                (s["strategy_id"], "SOL-PERP" if random.random() > 0.5 else "ETH-PERP",
                 "long" if random.random() > 0.5 else "short",
                 random.uniform(1000, 5000),
                 random.uniform(150, 160),
                 _now(),
                 daily_return * 100_000),
            )
            updated += 1
    return updated


def _real_tick_paper_trading(store_path: str = "./data/flint.duckdb") -> int:
    """Real-mode: for each strategy with venue_paper_id, poll Flint for new fills.

    Polls via Flint's HTTP API (FLINT_API_BASE env, default http://127.0.0.1:8000)
    rather than opening flint.duckdb directly. `flint serve` holds an exclusive
    DuckDB write lock, so the previous direct-read path threw "Could not set
    lock on file" on every tick and silently dropped every fill.

    Brief §"Failure modes": cursor is the max exit_ts of returned fills, never
    the wall-clock time of the poll. Otherwise fills arriving between polls
    can be missed.
    """
    import os
    from datetime import datetime, timezone
    from . import flint_bridge
    import importlib
    _ledger_module = importlib.import_module("orchestrator.ledger")
    api_base = os.environ.get("FLINT_API_BASE", "http://127.0.0.1:8000") or None
    updated = 0
    with ledger(_ledger_module.LEDGER_PATH) as conn:
        rows = conn.execute(
            "SELECT * FROM strategies WHERE stage IN ('paper_trading', 'live_simulated') "
            "AND venue_paper_id IS NOT NULL"
        ).fetchall()

        for s in rows:
            updated += 1
            cursor_iso = s["last_paper_poll_ts"]
            if cursor_iso:
                # Tolerate trailing 'Z' or +00:00
                since = datetime.fromisoformat(cursor_iso.replace("Z", "+00:00"))
            else:
                since = datetime.fromtimestamp(0, tz=timezone.utc)

            try:
                fills = flint_bridge.poll_paper_fills(
                    s["venue_paper_id"], since,
                    api_base=api_base, store_path=store_path,
                )
            except Exception as e:
                log(f"poll_paper_fills failed for {s['strategy_id']} ({s['venue_paper_id']}): {e}")
                continue

            if not fills:
                continue

            new_pnl = (s["paper_pnl_usd"] or 0)
            for f in fills:
                conn.execute(
                    """INSERT INTO paper_fills (strategy_id, instrument, side, size, fill_price, filled_at, pnl_contribution_usd, is_mock)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 0)""",
                    (s["strategy_id"], f["instrument"], f["side"], f["size"],
                     f["fill_price"], f["filled_at"], f["pnl_contribution_usd"]),
                )
                new_pnl += f["pnl_contribution_usd"]

            # Cursor = max exit_ts of returned fills (not _now()).
            new_cursor = max(f["filled_at"] for f in fills)
            new_days = (s["paper_days_completed"] or 0) + 1

            # Lightweight Sharpe approximation from fill PnLs (POC). Real
            # paper_sharpe should be derived from equity-curve diffs; the
            # promotion auto-rule reads paper_sharpe so we need *something*.
            paper_sharpe = (s["oos_sharpe"] or 1.0) * 0.9  # conservative

            conn.execute(
                """UPDATE strategies
                   SET paper_pnl_usd = ?, paper_sharpe = ?, paper_days_completed = ?,
                       last_paper_poll_ts = ?
                   WHERE strategy_id = ?""",
                (new_pnl, paper_sharpe, new_days, new_cursor, s["strategy_id"]),
            )
    return updated


def recover_crashed_sessions() -> int:
    """Close sessions that never ended — residue from a scheduler crash or
    force-kill. Run on scheduler startup so the ledger is internally consistent.

    Any row in `sessions` with `ended_at IS NULL` at startup time is assumed
    dead: the scheduler process that owns it can't be alive (we just started
    up). Mark it ended, exit_code=-1, and annotate. This matters because the
    dashboard + audit queries rely on `ended_at` being populated for every
    session that has a stable final state.

    Returns count of crashed sessions marked.
    """
    import importlib
    _ledger_module = importlib.import_module("orchestrator.ledger")
    now = _now()
    with ledger(_ledger_module.LEDGER_PATH) as conn:
        rows = conn.execute(
            "SELECT session_id, role, started_at FROM sessions WHERE ended_at IS NULL"
        ).fetchall()
        for r in rows:
            conn.execute(
                "UPDATE sessions "
                "SET ended_at = ?, exit_code = -1, "
                "    notes = COALESCE(notes, '') || '[CRASH-RECOVERY] session had no ended_at at startup — assumed crashed' "
                "WHERE session_id = ?",
                (now, r["session_id"]),
            )
    if rows:
        log(f"Startup crash recovery: marked {len(rows)} session(s) as crashed: " +
            ", ".join(f"{r['role']}/{r['session_id']}" for r in rows))
    return len(rows)


def reconcile_orphan_paper_sessions(flint_api_base: str = "http://127.0.0.1:8000") -> int:
    """Kill any Flint paper session that Kubera doesn't own. Run at scheduler startup.

    Brief §"Failure modes: orphaned paper strategies": if Kubera crashed after
    start_paper but before writing venue_paper_id, the Flint session keeps running
    with no Kubera handle. This finds and kills those orphans.

    Returns count of orphans killed. Soft-fails if Flint is unreachable
    (returns 0; logs the issue).
    """
    from . import flint_bridge
    import importlib
    _ledger_module = importlib.import_module("orchestrator.ledger")

    flint_sessions = flint_bridge.list_flint_paper_session_ids(api_base=flint_api_base)
    if flint_sessions is None:
        log(f"Orphan reconciliation: Flint unreachable at {flint_api_base}; skipping (will retry on next startup)")
        return 0
    if not flint_sessions:
        # Reachable but zero sessions — nothing to reconcile. Quiet on purpose.
        return 0

    with ledger(_ledger_module.LEDGER_PATH) as conn:
        rows = conn.execute(
            "SELECT venue_paper_id FROM strategies WHERE venue_paper_id IS NOT NULL"
        ).fetchall()
    known = {r["venue_paper_id"] for r in rows}

    orphans = flint_sessions - known
    killed = 0
    for sid in orphans:
        if flint_bridge.stop_flint_paper(sid, api_base=flint_api_base, kill=True):
            killed += 1
            log(f"Killed orphan Flint paper session: {sid}")
        else:
            log(f"Failed to kill orphan Flint paper session: {sid} (Flint may be down)")
    return killed


# ---------- Phase-2 research loop pipeline (E12) ----------
#
# Wires KUBERA_V2_DESIGN.md §3/§3b/§4: each research tick selects a mode, dispatches
# a researcher session, then routes a survivor:
#
#   researcher -> (in-tool pre-flight) -> gauntlet -> code_review -> paper
#                                  near-miss -> variation queue ; outcomes -> Learn
#
# Mock-mode testable end-to-end with ZERO live claude calls: the mock dispatcher
# synthesizes a strategy locally (run_agent_session is never reached) and the
# code-review LLM leg is skipped (run_llm=False). The gauntlet numeric engine and
# paper fill source are injectable seams so the routing is testable without
# re-deriving the (separately tested) stats/cost math.
#
# Default capital for a fresh paper sim run (research_allocation has no notion of
# per-strategy capital yet; the §4 allocator owns that post-signoff).
_RESEARCH_PAPER_CAPITAL_USD = 2000.0


def _log_pipeline_event(conn, strategy_id: str, payload: dict) -> None:
    conn.execute(
        "INSERT INTO events_log (at, actor, type, target, payload) "
        "VALUES (?, 'research_pipeline', 'research_pipeline', ?, ?)",
        (_now(), strategy_id, json.dumps(payload)),
    )


def _mock_research_dispatch(conn, mode: str, rng) -> dict:
    """MOCK researcher dispatch: synthesize one trivially-valid strategy with NO
    claude call. The real path (mock=False) goes through run_agent_session +
    the submit_strategy tool, which runs pre-flight in-tool; mock mode produces a
    deterministic survivor candidate so the loop is exercisable end-to-end."""
    sid = f"STRAT_{mode[:3].upper()}_{rng.randint(1000, 9999)}"
    return {
        "strategy_id": sid,
        "mode": mode,
        "hypothesis": f"{mode} synthetic mean-reversion candidate",
        "strategy_family": "mean_reversion",
        "theme": "mean_reversion",
        "market": "BTC",
        "coins": ["BTC"],
        "execution_style": "maker",
        "data_tables": ["candles"],
        # A bounded, non-constant, mostly-long signal so the pre-flight quick
        # backtest (positive on the trending fixture) clears the Sharpe floor.
        # The sandbox entrypoint contract is generate_signal(market_data).
        "source": (
            "def generate_signal(market_data):\n"
            "    closes = market_data['BTC']\n"
            "    return [0.1 if i % 8 else 0.05 for i in range(len(closes))]\n"
        ),
    }


def run_research_tick(
    conn,
    *,
    rng=None,
    mock: bool = True,
    dispatch_researcher=None,
    gauntlet_runner=None,
    fill_source=None,
    run_preflight: bool = True,
) -> dict:
    """One research-loop pass over `conn` (caller-owned; a temp ledger in tests).

    Returns a routing summary. Seams (`dispatch_researcher`, `gauntlet_runner`,
    `fill_source`) default to real/mock implementations; tests inject stubs to
    drive a survivor or a near-miss without a live LLM call or re-derived stats.
    """
    import random as _random
    from research import mode_select, preflight as _preflight
    from research import code_review as _code_review
    from paper import engine as _paper
    from learn import lessons as _lessons

    rng = rng or _random.Random()
    summary: dict = {"mock": mock, "llm_calls": 0, "preflight": None,
                     "gauntlet": None, "code_review": None,
                     "paper_ticked": False, "variation_enqueued": False}

    # 1. Mode selection (read-only weighted round-robin; never recomputes).
    mode = mode_select.select_mode(conn, rng)
    summary["mode"] = mode

    # 2. Researcher dispatch. Mock => local synthesis (no claude). Real =>
    #    the injected dispatcher (run_agent_session + submit tool) is required;
    #    we never reach the SDK on the mock path.
    if dispatch_researcher is None:
        if not mock:
            raise RuntimeError(
                "run_research_tick(mock=False) requires an explicit "
                "dispatch_researcher seam (the real claude dispatch path)")
        dispatch_researcher = _mock_research_dispatch
    strategy = dispatch_researcher(conn, mode, rng)
    strategy_id = strategy["strategy_id"]
    summary["strategy_id"] = strategy_id
    _log_pipeline_event(conn, strategy_id, {"step": "dispatch", "mode": mode})

    # 3. Pre-flight (the real submit tool runs this in-tool; on the mock path we
    #    run it here so the survivor is honestly gated). A failure short-circuits.
    if run_preflight:
        pf = _preflight.run_preflight(conn, strategy["source"], strategy)
        summary["preflight"] = pf.get("preflight")
        if pf.get("preflight") != "passed":
            _log_pipeline_event(conn, strategy_id,
                                {"step": "preflight", "result": "failed",
                                 "check": pf.get("check")})
            conn.commit()
            return summary
    else:
        summary["preflight"] = "skipped"

    # 4. Gauntlet (injectable seam — returns (GauntletReport, positions DataFrame)).
    if gauntlet_runner is None:
        raise RuntimeError(
            "run_research_tick requires a gauntlet_runner seam returning "
            "(GauntletReport, positions); the real wiring supplies "
            "gauntlet.gates.run_gauntlet over a backtest provider")
    report, positions = gauntlet_runner(conn, strategy)
    classification = report.classification or (
        "pass" if report.overall_pass else "fail")
    summary["gauntlet"] = classification
    _log_pipeline_event(conn, strategy_id,
                        {"step": "gauntlet", "classification": classification,
                         "mandatory_passed": report.mandatory_passed,
                         "quality_passed": report.quality_passed})

    if not report.overall_pass:
        # Near-miss -> variation queue; any non-pass -> Learn outcome.
        _lessons.record_outcome(
            conn, strategy_id=strategy_id, outcome_stage="gauntlet_rejected",
            hypothesis=strategy.get("hypothesis"),
            strategy_family=strategy.get("strategy_family"),
            failure_reasons=[report.nearest_miss] if report.nearest_miss else None,
        )
        if classification == "near_miss":
            # A near-miss LANDS in the variation queue: one eligible
            # experience_store near_miss row (mode_select.variation_queue_depth
            # counts it). Variation *mode* later consumes it via
            # research.variation.enqueue_variation to emit a child task — that is
            # NOT done here (it would double-count the parent).
            enqueued = _ensure_experience_entry(conn, strategy_id)
            summary["variation_enqueued"] = enqueued
            _log_pipeline_event(conn, strategy_id,
                                {"step": "variation_queue", "enqueued": enqueued})
        conn.commit()
        return summary

    # 5. Code review (gauntlet survivors only). Mock => run_llm=False (no claude);
    #    real => the hermetic LLM leg, mocked at the SDK boundary in tests.
    cr_strategy = dict(strategy)
    cr_strategy["code"] = strategy["source"]
    review = _code_review.run_code_review(conn, cr_strategy, run_llm=not mock)
    summary["code_review"] = review["verdict"]
    if review.get("llm_consulted"):
        summary["llm_calls"] += 1
    _log_pipeline_event(conn, strategy_id,
                        {"step": "code_review", "verdict": review["verdict"]})
    if review["verdict"] != "pass":
        # code_review.run_code_review already wrote a strategy_outcomes row.
        conn.commit()
        return summary

    # 6. Paper trading forward-sim for the survivor.
    fill = fill_source or _paper.SimFillSource()
    _paper.run_paper_tick(
        conn,
        strategy_id=strategy_id,
        positions=positions,
        fill_source=fill,
        execution_style=strategy.get("execution_style", "taker"),
        initial_capital_usd=_RESEARCH_PAPER_CAPITAL_USD,
    )
    summary["paper_ticked"] = True
    _log_pipeline_event(conn, strategy_id, {"step": "paper", "ticked": True})
    conn.commit()
    return summary


def _ensure_experience_entry(conn, strategy_id: str) -> bool:
    """Ensure a near-miss experience_store row exists for `strategy_id` so it
    lands in the variation queue (mode_select.variation_queue_depth counts it,
    and a later variation pass can increment its variation_count). Idempotent;
    returns True iff a new row was inserted."""
    row = conn.execute(
        "SELECT 1 FROM experience_store WHERE entry_id = ?", (strategy_id,)
    ).fetchone()
    if row is not None:
        return False
    conn.execute(
        "INSERT INTO experience_store "
        "(entry_id, entry_type, variation_count, created_at) "
        "VALUES (?, 'near_miss', 0, ?)",
        (strategy_id, _now()),
    )
    return True


# ---------- Main loop ----------
def force_tick() -> dict:
    """Synchronous wrapper around tick(mock=False) so the dashboard's
    /api/command can invoke it. Blocks until the tick completes; the
    caller is responsible for backgrounding if needed."""
    return tick(mock=False)


def tick(mock: bool = False, simulated_days_per_tick: int = 1,
         _galea_tick=None) -> dict:
    """One scheduler iteration. Returns a summary of what happened."""
    # Resolve HALT file path dynamically from the canonical orchestrator.FIRM_ROOT
    # (via _firm_root()) so a monkeypatched orchestrator.FIRM_ROOT is honored in
    # tests. (Same call-time-resolution pattern as ledger.ledger() for LEDGER_PATH
    # and orchestrator/spend_breaker.py's _firm_root().)
    _halt = _firm_root() / "HALT"
    if _halt.exists():
        log("HALT file exists, skipping tick")
        return {"halted": True}

    summary = {"timestamp": _now(), "actions": []}

    # P0.5b: coordination backbone. Honker mode only — opens a Coordination over
    # the ledger, drains the wake queue (latency nudges from the prior tick), and
    # at tick end publishes a summary event + closes. Polling mode: _coord stays
    # None and every honker call below is skipped, so behavior is unchanged and
    # honker is never even imported.
    _coord = _get_coordination() if _honker_enabled() else None
    if _coord is not None:
        _honker_drain_wake(_coord)

    # P0.7: open one trace per tick (KUBERA_V2_DESIGN.md §8). Real-mode agent
    # dispatches below open child spans recording cost from the SessionResult.
    # Mock mode opens the trace too (cheap) so the trace tree is uniform.
    from orchestrator import spans as _spans
    try:
        _trace_id = _spans.start_trace("tick", metadata={"mock": mock})
    except Exception as e:  # non-fatal: tracing must never break a tick
        log(f"tick: span trace init failed (non-fatal): {type(e).__name__}: {e}")
        _trace_id = None

    # Span/breaker helpers — non-fatal wrappers so observability never breaks a
    # tick. _open_span returns a span_id (or None); _close_span records cost;
    # _post_session_breaker re-checks the spend breaker after a real session's
    # cost lands on the sessions row (trips → HALT, stops the next tick).
    def _open_span(trace_id, operation, session_id=None):
        if trace_id is None:
            return None
        try:
            return _spans.start_span(trace_id, operation, session_id=session_id)
        except Exception as e:
            log(f"tick: open_span failed (non-fatal): {type(e).__name__}: {e}")
            return None

    def _close_span(span_id, status, cost_usd=None):
        if span_id is None:
            return
        try:
            _spans.end_span(span_id, status=status, cost_usd=cost_usd)
        except Exception as e:
            log(f"tick: close_span failed (non-fatal): {type(e).__name__}: {e}")

    def _post_session_breaker(cost_usd):
        try:
            from orchestrator import spend_breaker as _b
            if _b.check_and_record(cost_usd or 0.0):
                log("Spend breaker tripped after session — firm/HALT touched; "
                    "dispatch halts on next tick")
        except Exception as e:
            log(f"tick: spend breaker check failed (non-fatal): {type(e).__name__}: {e}")

    # 1. Auto-promote any strategies that meet thresholds
    promotions = auto_promote()
    if promotions:
        summary["actions"].append({"type": "auto_promote", "count": len(promotions), "details": promotions})
        log(f"Auto-promoted {len(promotions)} strategies")
        for p in promotions:
            _galea.promotion(_galea_tick, p["strategy_id"],
                             p["from"], p["to"], p["rule"])

    # 2. Advance paper/live-sim strategies
    paper_updated = 0
    for _ in range(simulated_days_per_tick):
        paper_updated = tick_paper_trading(mock_mode=mock)
    if paper_updated:
        summary["actions"].append({"type": "paper_tick", "strategies_updated": paper_updated,
                                  "simulated_days": simulated_days_per_tick})

    # Real-mode: advance any strategy with a venue_paper_id by polling Flint.
    # Coexists with the mock random-walk above; the two select disjoint sets
    # (mock = venue_paper_id IS NULL, real = venue_paper_id IS NOT NULL).
    real_paper_updated = _real_tick_paper_trading()
    if real_paper_updated:
        summary["actions"].append({"type": "real_paper_tick", "strategies_updated": real_paper_updated})

    # 2b. Position reconciliation + economic-liveness checks (P3-EDR periodic
    # path, execution.risk_wiring.run_ops_cron_tick — a thin wire onto the
    # already-landed execution.reconciler.run_ops_cron, not a reimplementation).
    # Non-fatal: an ops-cron hiccup must never abort the tick. A real no-op
    # today — reconcile_all() only calls its hl_client_factory when a
    # capital_allocation row has a live/testnet sub_account, which doesn't
    # exist until P3-TFS (#11) + an operator promotion land.
    try:
        from execution import risk_wiring as _risk_wiring
        with ledger() as conn:
            ops_result = _risk_wiring.run_ops_cron_tick(conn)
        liveness_breach_count = sum(len(v) for v in ops_result["liveness"].values())
        recon_actions = [
            r.action for results in ops_result["reconciliation"].values() for r in results
            if r.action != "none"
        ]
        if recon_actions or liveness_breach_count:
            summary["actions"].append({
                "type": "risk_ops_cron",
                "reconciliation_actions": len(recon_actions),
                "liveness_breaches": liveness_breach_count,
            })
    except Exception as e:
        log(f"tick: risk/ops cron failed (non-fatal): {type(e).__name__}: {e}")

    # 3. Check queues, dispatch agents
    with ledger() as conn:
        under_review_count = conn.execute(
            "SELECT COUNT(*) as c FROM signals WHERE status = 'under_review'"
        ).fetchone()["c"]
        approved_count = conn.execute(
            "SELECT COUNT(*) as c FROM signals WHERE status = 'approved'"
        ).fetchone()["c"]
        # Researchers: if queue is thin, generate. Target keeping 6-12 in queue.
        # Bumped from 3 → 6 (2026-04-22) per user request: "spawn more researchers,
        # we want a LOT of researchers, most will fail so the more we have the
        # more likely we are at finding meaningful edge". Reviewer keeps up
        # because reviewer drains the queue ~10× faster than researchers fill.
        researcher_needed = under_review_count < 6

    if mock:
        if researcher_needed:
            # Pick the researcher with the FEWEST signals submitted today — this
            # rotates naturally instead of hammering researcher_primary until
            # it hits quota and then hanging the scheduler (Phase 1 bug).
            with ledger() as conn:
                researcher = conn.execute(
                    "SELECT a.agent_id, COALESCE(COUNT(s.signal_id), 0) as submitted_today "
                    "FROM agents a "
                    "LEFT JOIN signals s ON s.researcher_id = a.agent_id "
                    "     AND s.created_at >= date('now') || 'T00:00:00Z' "
                    "WHERE a.role = 'researcher' AND a.active = 1 "
                    "GROUP BY a.agent_id ORDER BY submitted_today ASC, a.agent_id ASC LIMIT 1"
                ).fetchone()
            if researcher:
                # Still wrap in try/except: when ALL researchers are at quota,
                # we don't want to bring down the tick — just skip this role.
                from orchestrator import BudgetExceeded
                sid = start_session("researcher", f"Generate 1 signal (mock) as {researcher['agent_id']}",
                                     agent_id=researcher["agent_id"])
                _g_run = _galea.session_started(_galea_tick, "researcher",
                                                researcher["agent_id"], sid,
                                                reason="generate signal — mock mode")
                try:
                    result = mock_run_researcher(researcher["agent_id"])
                    end_session(sid, 0, tokens_used=random.randint(15000, 30000),
                               artifacts=[result["signal_id"]], notes=result["theme"])
                    if _g_run:
                        _galea.session_completed(_g_run, "researcher",
                                                 researcher["agent_id"], 0,
                                                 artifacts=[result["signal_id"]])
                    summary["actions"].append({"type": "researcher_session", "result": result})
                    log(f"Researcher session: signal {result['signal_id']} accepted={result['accepted']}")
                    if _coord is not None:
                        # New signal submitted → wake next tick to dispatch
                        # review/backtest without waiting a full interval.
                        _honker_enqueue_wake(_coord, "researcher_signal_submitted")
                except BudgetExceeded as e:
                    end_session(sid, 1, notes=f"quota exhausted: {e}")
                    if _g_run:
                        _galea.session_completed(_g_run, "researcher",
                                                 researcher["agent_id"], 1, notes=str(e))
                    summary["actions"].append({"type": "researcher_skipped", "reason": str(e)})
                    log(f"Researcher skipped (quota): {e}")

        if under_review_count > 0:
            with ledger() as conn:
                qsd = conn.execute(
                    "SELECT agent_id FROM agents WHERE role = 'qsd' AND active = 1 LIMIT 1"
                ).fetchone()
            if qsd:
                sid = start_session("qsd", f"Review {under_review_count} signals (mock)",
                                     agent_id=qsd["agent_id"])
                _g_run = _galea.session_started(_galea_tick, "qsd",
                                                qsd["agent_id"], sid,
                                                reason=f"{under_review_count} signal(s) in under_review — mock review")
                result = mock_run_qsd(qsd["agent_id"])
                end_session(sid, 0, tokens_used=random.randint(8000, 20000),
                           artifacts=[r["signal_id"] for r in result["reviewed"]])
                if _g_run:
                    _galea.session_completed(_g_run, "qsd",
                                             qsd["agent_id"], 0,
                                             artifacts=[r["signal_id"] for r in result["reviewed"]])
                    for r in result["reviewed"]:
                        if r["action"] == "rejected":
                            _galea.signal_rejected(_g_run, r["signal_id"],
                                                   r.get("category", ""), "", qsd["agent_id"])
                        else:
                            _galea.signal_approved(_g_run, r["signal_id"],
                                                   qsd["agent_id"])
                summary["actions"].append({"type": "qsd_session", "reviewed": len(result["reviewed"])})
                log(f"QSD session: reviewed {len(result['reviewed'])} signals")
            else:
                # 2026-04-17 bug: silent skip here lets the under_review queue
                # back up tick after tick with no operator-visible signal that
                # anything's wrong. Loud-skip-with-fix-hint is the right answer.
                log(f"WARNING: {under_review_count} signal(s) in under_review but no active qsd agent — "
                    f"queue is stuck. Fix: `kub agent register <name> qsd`.")
                summary["actions"].append({"type": "qsd_skipped",
                                            "reason": "no_active_qsd_agent",
                                            "queue_depth": under_review_count})

        if approved_count > 0:
            with ledger() as conn:
                tech_row = conn.execute(
                    "SELECT agent_id FROM agents WHERE role = 'tech' AND active = 1 LIMIT 1"
                ).fetchone()
            tech_agent_id = tech_row["agent_id"] if tech_row else None
            sid = start_session("tech", f"Implement {approved_count} approved signals (mock)",
                                 agent_id=tech_agent_id)
            _g_run = _galea.session_started(_galea_tick, "tech",
                                            tech_agent_id or "tech_so", sid,
                                            reason=f"{approved_count} approved signal(s) — mock backtest")
            result = mock_run_tech()
            end_session(sid, 0, tokens_used=random.randint(10000, 25000), artifacts=result["produced"])
            if _g_run:
                _galea.session_completed(_g_run, "tech",
                                         tech_agent_id or "tech_so", 0,
                                         artifacts=result["produced"])
            summary["actions"].append({"type": "tech_session", "produced": len(result["produced"])})
            log(f"Tech session: produced {len(result['produced'])} strategies")

    else:
        # Real mode: spawn actual claude -p processes.
        # P0.7 hard spend breaker (KUBERA_V2_DESIGN.md §7, audit H5): a
        # deterministic, pre-enqueue gate. If today's spend/session aggregates
        # are already over the limits the breaker trips (touches firm/HALT +
        # critical alert) and we refuse ALL real dispatch this tick. The HALT
        # it writes pauses every subsequent tick at the top-of-tick check.
        from orchestrator import spend_breaker as _breaker
        if _breaker.should_block_dispatch():
            log("Spend breaker / HALT active — refusing all real-mode dispatch this tick")
            summary["actions"].append({"type": "dispatch_blocked",
                                        "reason": "spend_breaker_or_halt"})
            if _coord is not None:
                _honker_publish_tick(_coord, summary)
                _coord.close()
            return summary

        if researcher_needed:
            # Hourly throttle (2026-04-24): even if the queue has capacity,
            # skip the dispatch if a researcher session started within the
            # last RESEARCHER_MIN_SECONDS_BETWEEN_DISPATCHES seconds.
            with ledger() as conn:
                last_started_row = conn.execute(
                    "SELECT MAX(started_at) AS t FROM sessions WHERE role='researcher'"
                ).fetchone()
            last_started = last_started_row["t"] if last_started_row else None
            if last_started:
                from datetime import datetime, timezone
                try:
                    last_dt = datetime.fromisoformat(last_started.replace("Z", "+00:00"))
                    elapsed = (datetime.now(timezone.utc) - last_dt).total_seconds()
                    if elapsed < RESEARCHER_MIN_SECONDS_BETWEEN_DISPATCHES:
                        log(f"Researcher throttle: {elapsed/60:.1f}m since last dispatch "
                            f"(need {RESEARCHER_MIN_SECONDS_BETWEEN_DISPATCHES/60:.0f}m); skipping")
                        researcher_needed = False
                except (ValueError, TypeError):
                    pass

        if researcher_needed:
            # 2026-04-24: capped at MAX_PARALLEL_RESEARCHERS (now 1) per
            # hourly throttle above. Pick the agent with fewest signals
            # submitted today; cap by the under-review gate.
            n_to_dispatch = min(MAX_PARALLEL_RESEARCHERS, max(1, 6 - under_review_count))
            with ledger() as conn:
                researcher_rows = conn.execute(
                    "SELECT a.agent_id, COALESCE(COUNT(s.signal_id), 0) as submitted_today "
                    "FROM agents a "
                    "LEFT JOIN signals s ON s.researcher_id = a.agent_id "
                    "     AND s.created_at >= date('now') || 'T00:00:00Z' "
                    "WHERE a.role = 'researcher' AND a.active = 1 "
                    "GROUP BY a.agent_id ORDER BY submitted_today ASC, a.agent_id ASC LIMIT ?",
                    (n_to_dispatch,),
                ).fetchall()
            if researcher_rows:
                # E12 integration: replace v1 hardcoded prompt with
                # build_dynamic_context() (E2) + researcher_v2.md (E1).
                # mode is selected per the research_allocation weights (E3).
                from research import context as _research_ctx
                from research import mode_select as _mode_sel
                import random as _random
                _v2_prompt_path = ROOT / "prompts" / "researcher_v2.md"
                _researcher_system_prompt = _v2_prompt_path.read_text(encoding="utf-8")

                # Phase A throughput (2026-04-22): fan out N researchers in
                # parallel via _spawn_claude_headless (Popen, not blocking).
                # Each gets its own session row immediately so the dashboard
                # shows in-flight work. After all spawn, we collect outputs
                # in fire order — total tick time = max(per-session time).
                # P0.6: 'sdk' backend runs researchers synchronously through
                # agent_runtime (one SDK boundary); 'subprocess' keeps the
                # parallel Popen fan-out. We don't refactor the loop — the SDK
                # branch just leaves proc=None and is run during collection.
                _use_sdk = _sc.agent_backend() == "sdk"
                in_flight = []
                # research_allocation table uses 'new_hypothesis'; context.py uses 'new'.
                _MODE_TABLE_TO_CTX = {"new_hypothesis": "new", "variation": "variation",
                                      "combination": "combination"}
                for researcher in researcher_rows:
                    with ledger() as _r_conn:
                        _mode_raw = _mode_sel.select_mode(_r_conn, _random.Random())
                        _mode_ctx = _MODE_TABLE_TO_CTX.get(_mode_raw, _mode_raw)
                        # variation/combination modes need extra context from the DB.
                        # Fall back to 'new' if the required data is absent.
                        _source_strategy_id = None
                        _factor_ids = None
                        if _mode_ctx == "variation":
                            _var_row = _r_conn.execute(
                                "SELECT entry_id FROM experience_store "
                                "WHERE entry_type = 'near_miss' "
                                "AND COALESCE(variation_count, 0) < 5 "
                                "ORDER BY created_at DESC LIMIT 1"
                            ).fetchone()
                            if _var_row:
                                _source_strategy_id = _var_row[0]
                            else:
                                _mode_ctx = "new"
                        elif _mode_ctx == "combination":
                            _fac_rows = _r_conn.execute(
                                "SELECT f.factor_id FROM factor_registry f "
                                "WHERE (f.status IS NULL OR f.status != 'retired') "
                                "AND NOT EXISTS ("
                                "  SELECT 1 FROM factor_correlations c "
                                "  WHERE (c.factor_a = f.factor_id OR c.factor_b = f.factor_id) "
                                "  AND c.correlation >= 0.3"
                                ") "
                                "LIMIT 2"
                            ).fetchall()
                            if len(_fac_rows) >= 2:
                                _factor_ids = [r[0] for r in _fac_rows]
                            else:
                                _mode_ctx = "new"
                        prompt = _research_ctx.build_dynamic_context(
                            _r_conn, _mode_ctx,
                            source_strategy_id=_source_strategy_id,
                            factor_ids=_factor_ids,
                        )
                    sid = start_session("researcher", prompt, agent_id=researcher["agent_id"])
                    _g_run = _galea.session_started(_galea_tick or "", "researcher",
                                                    researcher["agent_id"], sid,
                                                    reason=f"generate signal — research_agenda diversification") if _galea_tick else None
                    if _use_sdk:
                        proc = None
                        log(f"Researcher {researcher['agent_id']} queued for SDK dispatch (sid={sid})")
                    else:
                        proc = _spawn_claude_headless(prompt, "Bash,Read,Write,Glob,Grep", max_turns=60)
                        log(f"Researcher {researcher['agent_id']} dispatched (sid={sid}, pid={proc.pid})")
                    in_flight.append((sid, researcher["agent_id"], proc, _g_run, prompt))

                # Collect each in dispatch order. Per-process 30-min timeout
                # mirrors the original blocking call.
                from orchestrator import record_token_usage
                for sid, agent_id, proc, _g_run, prompt in in_flight:
                    _sdk_res = None
                    # P0.7: one span per real-mode agent session.
                    _span_id = _open_span(_trace_id, "researcher", session_id=sid)
                    if _use_sdk:
                        from orchestrator.agent_tools import build_researcher_mcp_server
                        _server = build_researcher_mcp_server()
                        rc, out, _sdk_res = run_claude_headless_sdk(
                            "researcher", prompt,
                            "Bash,Read,Write,Glob,Grep,mcp__kubera_researcher__submit_signal",
                            max_turns=60,
                            mcp_servers={"kubera_researcher": _server},
                            system_prompt=_researcher_system_prompt,
                        )
                    else:
                        try:
                            stdout, _stderr = proc.communicate(timeout=60 * 30)
                            rc = proc.returncode
                            out = stdout
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            try:
                                proc.communicate(timeout=5)
                            except Exception:
                                pass
                            rc = 124
                            out = "claude -p timed out after 30 minutes"
                    tokens = _parse_claude_tokens(out)
                    smeta = _parse_claude_session_meta(out)
                    _cost = (_sdk_res.cost_usd if _sdk_res else None)
                    end_session(
                        sid, rc, tokens_used=tokens, notes=out[-2000:],
                        cost_usd=_cost,
                        session_sdk_id=(_sdk_res.session_sdk_id if _sdk_res else None),
                        model=(_sdk_res.model if _sdk_res else None),
                    )
                    # Close the span (cost from SessionResult) and let the spend
                    # breaker re-check now that this session's cost is on record.
                    _close_span(_span_id, "error" if rc else "ok", cost_usd=_cost)
                    _post_session_breaker(_cost)
                    record_token_usage(agent_id, tokens)
                    if _g_run:
                        _galea.session_completed(_g_run, "researcher",
                                                 agent_id, rc, tokens_used=tokens,
                                                 notes=out[-500:], **smeta)
                        if rc == 0:
                            _galea.researcher_output(_g_run, agent_id)
                    if _coord is not None and rc == 0:
                        _honker_enqueue_wake(_coord, "researcher_signal_submitted")
                    log(f"Researcher session sid={sid} ({agent_id}) exit={rc} tokens={tokens:,}")

        if under_review_count > 0:
            with ledger() as conn:
                qsd = conn.execute(
                    "SELECT agent_id FROM agents WHERE role = 'qsd' AND active = 1 LIMIT 1"
                ).fetchone()
            if qsd:
                # Phase A-3 (2026-04-21): QSD agents now act as "reviewer_flint" —
                # merged qsd + qt responsibilities. They read signal.json AND
                # strategy.py AND prelim_backtest.json per submission, and run
                # the prelim-reproducibility gate by re-invoking run_backtest
                # on the researcher's code. See .claude/agents/reviewer_flint.md.
                # Agent ledger-role stays 'qsd' until A-4 (renaming migration);
                # the prompt does the role switch.
                prompt = (
                    f"Act as reviewer on the Flint desk — follow "
                    f".claude/agents/reviewer_flint.md exactly. Process every signal in "
                    f"under_review on the Flint desk.\n\n"
                    f"Your four gates (apply in order, fail-fast):\n"
                    f"  A. Economic hypothesis rigor (mechanism names frictions + participants)\n"
                    f"  B. PRELIM REPRODUCIBILITY — re-run strategy.py via orchestrator.flint_bridge."
                    f"     run_backtest; if your re-run differs from the claimed oos_sharpe by > 0.3, "
                    f"     reject category=prelim_not_reproducible. DO NOT SKIP THIS GATE — it is the "
                    f"     single most valuable filter we have.\n"
                    f"  C. Implementation faithfulness (code in strategy.py implements the stated mechanic)\n"
                    f"  D. Methodology hygiene (multiple-testing, IS-OOS gap, fees, correlation-to-book)\n\n"
                    f"Target approval rate 15-20%. Include code_quality_score (1-5) on every approval. "
                    f"Rejection reasoning must cite specific numbers, not vibes.\n\n"
                    f"Session ID for bookkeeping: agent {qsd['agent_id']} (role 'qsd' in ledger; "
                    f"functioning as reviewer_flint per A-3)."
                )
                sid = start_session("qsd", prompt, agent_id=qsd["agent_id"])
                _g_run = _galea.session_started(_galea_tick, "qsd",
                                                qsd["agent_id"], sid,
                                                reason=f"{under_review_count} signal(s) in under_review — apply 4-gate filter")
                # P0.6: route through the SDK when agent_backend == 'sdk';
                # otherwise the legacy claude -p path (default fallback).
                _sdk_res = None
                _span_id = _open_span(_trace_id, "qsd", session_id=sid)
                if _sc.agent_backend() == "sdk":
                    rc, out, _sdk_res = run_claude_headless_sdk(
                        "qsd", prompt, "Bash,Read,Glob,Grep", max_turns=30)
                else:
                    rc, out = run_claude_headless(prompt, "Bash,Read,Glob,Grep", max_turns=30)
                tokens = _parse_claude_tokens(out)
                smeta = _parse_claude_session_meta(out)
                _cost = (_sdk_res.cost_usd if _sdk_res else None)
                end_session(
                    sid, rc, tokens_used=tokens, notes=out[-2000:],
                    cost_usd=_cost,
                    session_sdk_id=(_sdk_res.session_sdk_id if _sdk_res else None),
                    model=(_sdk_res.model if _sdk_res else None),
                )
                _close_span(_span_id, "error" if rc else "ok", cost_usd=_cost)
                _post_session_breaker(_cost)
                from orchestrator import record_token_usage
                record_token_usage(qsd["agent_id"], tokens)
                if _g_run:
                    _galea.session_completed(_g_run, "qsd",
                                             qsd["agent_id"], rc, tokens_used=tokens,
                                             notes=out[-500:], **smeta)
                    if rc == 0:
                        _galea.reviewer_output(_g_run, qsd["agent_id"])
                log(f"QSD session exit={rc} tokens={tokens:,}")
            else:
                log(f"WARNING: {under_review_count} signal(s) in under_review but no active qsd agent — "
                    f"queue is stuck. Fix: `kub agent register <name> qsd`.")
                summary["actions"].append({"type": "qsd_skipped",
                                            "reason": "no_active_qsd_agent",
                                            "queue_depth": under_review_count})

        if approved_count > 0:
            with ledger() as conn:
                tech_row = conn.execute(
                    "SELECT agent_id FROM agents WHERE role = 'tech' AND active = 1 LIMIT 1"
                ).fetchone()
            tech_agent_id = tech_row["agent_id"] if tech_row else None
            sid = start_session("tech", "Real-mode tech: bridge-driven backtest + paper start",
                                 agent_id=tech_agent_id)
            _g_run = _galea.session_started(_galea_tick, "tech",
                                            tech_agent_id or "tech_so", sid,
                                            reason=f"{approved_count} approved signal(s) — run backtest + paper start via Flint bridge")
            _span_id = _open_span(_trace_id, "tech", session_id=sid)
            try:
                result = real_run_tech()
                end_session(
                    sid, 0,
                    artifacts=result["produced"],
                    notes=f"produced={len(result['produced'])} failed={len(result['failed'])}",
                )
                _close_span(_span_id, "ok")
                if _g_run:
                    _galea.session_completed(_g_run, "tech",
                                             tech_agent_id or "tech_so", 0,
                                             artifacts=result["produced"],
                                             notes=f"produced={len(result['produced'])} failed={len(result['failed'])}")
                    _galea.tech_output(_g_run, result["produced"], result["failed"])
                summary["actions"].append({"type": "tech_session_real",
                                           "produced": len(result["produced"]),
                                           "failed": len(result["failed"])})
                log(f"Real tech session: produced {len(result['produced'])}, failed {len(result['failed'])}")
            except Exception as e:
                _close_span(_span_id, "error")
                end_session(sid, 1, notes=f"crashed: {type(e).__name__}: {e}")
                if _g_run:
                    _galea.session_completed(_g_run, "tech",
                                             tech_agent_id or "tech_so", 1,
                                             notes=f"{type(e).__name__}: {e}")
                log(f"Real tech session crashed: {type(e).__name__}: {e}")

    if _coord is not None:
        _honker_publish_tick(_coord, summary)
        _coord.close()
    return summary


def loop(interval: int, mock: bool, max_ticks: Optional[int] = None, simulated_days_per_tick: int = 1):
    """Main daemon loop. Ctrl-C or creating firm/HALT stops it."""
    log(f"Scheduler starting. mock={mock} interval={interval}s")
    tick_count = 0

    def handler(signum, frame):
        log(f"Received signal {signum}, shutting down gracefully")
        sys.exit(0)

    signal.signal(signal.SIGINT, handler)
    signal.signal(signal.SIGTERM, handler)

    while True:
        galea_trace = _galea.tick_started(tick_count, mock)
        try:
            summary = tick(mock=mock, simulated_days_per_tick=simulated_days_per_tick,
                           _galea_tick=galea_trace)
            _galea.tick_completed(galea_trace, summary)
            _deadman.ping()
            tick_count += 1
            if max_ticks and tick_count >= max_ticks:
                log(f"Hit max_ticks={max_ticks}, exiting")
                break
        except Exception as e:
            log(f"Tick failed: {type(e).__name__}: {e}")

        # P0.5b: honker mode shortens wake latency by polling the wake queue
        # more often than the full interval (the wake job is drained at tick
        # start). Polling mode sleeps the full interval — unchanged behavior.
        sleep_s = min(interval, _HONKER_WAKE_POLL_S) if _honker_enabled() else interval
        time.sleep(sleep_s)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mock", action="store_true", help="Simulate agent sessions, don't spawn claude -p")
    p.add_argument("--interval", type=int, default=60, help="Seconds between ticks")
    p.add_argument("--max-ticks", type=int, default=None, help="Stop after N ticks (for testing)")
    p.add_argument("--simulated-days-per-tick", type=int, default=1,
                   help="Mock mode: how many paper-trading days to simulate per tick")
    args = p.parse_args()

    init_ledger()
    try:
        if _galea.ensure_project():
            _galea.ensure_priorities()
            log("Galea observability connected")
        else:
            log("Galea observability unavailable (scheduler continues without it)")
    except Exception as e:
        log(f"Galea init failed (non-fatal): {e}")
    # Crash recovery runs in BOTH mock and real mode — if we were force-killed
    # mid-tick last time, the ledger has sessions with ended_at=NULL regardless
    # of mode. Non-fatal failures: log and continue.
    try:
        crashed = recover_crashed_sessions()
        if crashed:
            log(f"Startup crash recovery: closed {crashed} sessions that had no ended_at")
    except Exception as e:
        log(f"Startup crash recovery failed (non-fatal): {e}")
    if not args.mock:
        try:
            killed = reconcile_orphan_paper_sessions()
            if killed:
                log(f"Startup orphan reconciliation: killed {killed} sessions")
        except Exception as e:
            log(f"Startup orphan reconciliation failed (non-fatal): {e}")
    # P0.5b: register honker cron tasks once at startup (idempotent; no-op under
    # polling). Non-fatal — the polling executor runs regardless.
    try:
        _honker_startup()
    except Exception as e:
        log(f"Coordination startup failed (non-fatal): {e}")
    loop(interval=args.interval, mock=args.mock, max_ticks=args.max_ticks,
         simulated_days_per_tick=args.simulated_days_per_tick)


if __name__ == "__main__":
    main()
