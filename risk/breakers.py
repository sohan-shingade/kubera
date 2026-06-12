"""Circuit breakers — Layer 3 of the risk engine (E8).

Implements the 8-breaker table from KUBERA_V2_DESIGN.md §2 Layer 3
(lines ~1071-1117) exactly:

| Pri | Trigger                       | Action        | Recovery                                  |
|-----|-------------------------------|---------------|-------------------------------------------|
| 1   | firm/HALT exists              | halt_all      | human removes file                         |
| 2   | portfolio daily loss > 3%     | halt_all      | next calendar day + human un-halt          |
| 3   | venue outage                  | degraded      | API healthy 1hr + human confirm            |
| 4   | USDC depeg > 2% (>5% flatten) | reduce_all_50 | peg within 0.5% for 4hrs + human confirm   |
| 5   | liquidation cascade           | defensive     | OI recovery + funding normal + 4hrs (auto) |
| 6   | funding spike > 0.5%/hr       | reduce_50     | within 1 sigma (30d hourly) for 4hrs (auto)|
| 7   | strategy max DD exceeded      | retire        | no auto-recovery (dead)                    |
| 8   | stale price > 60s             | halt_pair     | fresh price received (auto)                |

Composition (flow #16): on co-fire the highest priority (lowest number)
governs; lower contradictory actions are recorded in circuit_breaker_log but
NOT executed. Breakers at the governing priority all execute (e.g. two
simultaneous strategy retires).

Numeric thresholds are read from the seeded `risk_limits` table
(orchestrator/seeds.py), never hardcoded; a disabled row (enabled=0) disables
its breaker. The USDC flatten escalation (5%), cascade OI-drop (10%/1h) and
cascade funding-spike (0.5%/hr, independent of P6's row) have no seeded row
yet — they are looked up by limit_id first and fall back to the design-table
values; a present-but-disabled row disables that component (no fallback). Recovery durations (1h / 4h) come from the design
recovery column (free text in risk_limits) and are module constants with
citations.

Phase 1 actions = deterministic state changes + alerts via
orchestrator.alerts.alert (no live orders — that is Phase 3). All logic is
pure given inputs: `now` and all timestamps are injected, never read from the
wall clock; the firm/HALT check uses an injected path.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Mapping
import sqlite3

from orchestrator.alerts import alert


# ---------------------------------------------------------------------------
# Recovery durations — design §2 Layer 3 recovery column
# ---------------------------------------------------------------------------
VENUE_HEALTHY_SECONDS = 3600.0       # "API healthy 1hr"
PEG_STABLE_SECONDS = 4 * 3600.0      # "Peg within 0.5% for 4hrs"
CASCADE_STABLE_SECONDS = 4 * 3600.0  # "OI recovery 5% + funding normal + 4hrs"
FUNDING_STABLE_SECONDS = 4 * 3600.0  # "Funding within 1 sigma ... for 4hrs"

# Fallbacks for design values without a seeded risk_limits row (looked up by
# limit_id first so an operator can seed/override them later).
_FALLBACK_THRESHOLDS = {
    "usdc_depeg_flatten": 5.0,        # §2 Layer 3: "> 5% flatten"
    "cascade_oi_drop_pct_1h": 10.0,   # §2 cascade detector: OI drop > 10%/1h
    # P5's funding-spike component — same default as P6's funding_spike_reduce
    # (§2 Layer 3: "> 0.5%/hr") but resolved via its OWN limit_id so the two
    # breakers stay independent: disabling P6 never disarms the cascade.
    "cascade_funding_spike": 0.5,
}

# limit_id keys for the seeded breaker thresholds (orchestrator/seeds.py).
_LIMIT_IDS = (
    "daily_loss_halt",        # priority 2: 3.0 (% NAV)
    "usdc_depeg_reduce",      # priority 4: 2.0 (%)
    "funding_spike_reduce",   # priority 6: 0.5 (%/hr)
    "strategy_max_drawdown",  # priority 7: 20.0 (%)
    "stale_price_halt",       # priority 8: 60.0 (s)
)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BreakerInputs:
    """Snapshot of everything the breakers evaluate. All injected — no I/O
    inside evaluate() except the existence check on the injected halt_file."""
    halt_file: Path
    daily_loss_pct: float                       # positive = loss, % of NAV
    venue_outage: bool
    usdc_deviation_pct: float                   # abs deviation from $1, %
    oi_drop_pct_1h: float                       # positive = drop, %
    funding_rate_pct_per_hr: float              # abs funding rate, %/hr
    strategy_drawdown_pct: Mapping[str, float]  # strategy_id -> DD from HWM, %
    price_age_seconds: Mapping[str, float]      # pair -> seconds since last px


@dataclass(frozen=True)
class RecoveryInputs:
    """Recovery-side observations. *_since timestamps mark the start of the
    continuous period during which the recovery condition has held."""
    halt_file: Path
    venue_healthy_since: datetime | None
    usdc_within_band_since: datetime | None      # deviation <= 0.5% since
    funding_within_1sigma_since: datetime | None  # within 1σ of 30d hourly σ
    cascade_normal_since: datetime | None         # OI recovered + funding normal
    price_age_seconds: Mapping[str, float]


@dataclass
class FiredBreaker:
    priority: int
    trigger_type: str
    action: str
    trigger_value: float
    scope: str | None = None      # strategy_id (pri 7) or pair (pri 8)
    executed: bool = False        # set by compose()


@dataclass(frozen=True)
class BreakerState:
    """Minimal persisted state of a previously fired breaker, for recovery."""
    priority: int
    trigger_type: str
    triggered_at: datetime
    scope: str | None = None


@dataclass(frozen=True)
class Decision:
    """Composed outcome: single governing action + every fired breaker with
    its executed flag set per the flow #16 rule."""
    action: str | None
    priority: int | None
    fired: list[FiredBreaker] = field(default_factory=list)


@dataclass(frozen=True)
class RecoveryResult:
    can_resume: bool
    needs_human: bool
    reason: str


@dataclass
class DegradedModeState:
    """Phase 1 degraded mode = state + alert hooks. The Phase 3 execution
    layer adds the reduce-only IOC flatten loop + 15-min operator paging."""
    active: bool = False
    entered_at: datetime | None = None
    reason: str = ""

    def enter(self, now: datetime, reason: str) -> None:
        if self.active:
            return  # idempotent — keep original entered_at, no duplicate alert
        self.active = True
        self.entered_at = now
        self.reason = reason
        alert("critical", "Degraded mode entered", reason)

    def exit(self, now: datetime) -> None:
        if not self.active:
            return
        alert("info", "Degraded mode exited",
              f"entered_at={self.entered_at.isoformat()} exited_at={now.isoformat()}")
        self.active = False
        self.entered_at = None
        self.reason = ""


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------

def load_thresholds(conn: sqlite3.Connection) -> dict[str, float]:
    """Read enabled breaker thresholds from risk_limits.

    Returns {limit_id: threshold} for enabled rows; a disabled seeded row is
    omitted, which disables that breaker in evaluate(). Design values without
    a seeded row fall back to _FALLBACK_THRESHOLDS unless a row exists.
    """
    rows = conn.execute(
        "SELECT limit_id, threshold, enabled FROM risk_limits").fetchall()
    by_id = {r[0]: (float(r[1]), bool(r[2])) for r in rows}
    thresholds: dict[str, float] = {}
    for limit_id in _LIMIT_IDS:
        if limit_id in by_id:
            value, enabled = by_id[limit_id]
            if enabled:
                thresholds[limit_id] = value
    for limit_id, fallback in _FALLBACK_THRESHOLDS.items():
        if limit_id in by_id:
            value, enabled = by_id[limit_id]
            if enabled:
                thresholds[limit_id] = value
        else:
            thresholds[limit_id] = fallback
    return thresholds


# ---------------------------------------------------------------------------
# Evaluate — which breakers fire (strictly > threshold per design table)
# ---------------------------------------------------------------------------

def evaluate(inputs: BreakerInputs,
             thresholds: Mapping[str, float]) -> list[FiredBreaker]:
    """Return fired breakers sorted by priority. Deterministic given inputs."""
    fired: list[FiredBreaker] = []

    # Priority 1 — firm/HALT file (injected path; no threshold — always armed)
    if inputs.halt_file.exists():
        fired.append(FiredBreaker(1, "firm_halt", "halt_all", 1.0))

    # Priority 2 — portfolio daily loss
    th = thresholds.get("daily_loss_halt")
    if th is not None and inputs.daily_loss_pct > th:
        fired.append(FiredBreaker(2, "daily_loss", "halt_all",
                                  inputs.daily_loss_pct))

    # Priority 3 — venue outage (boolean — always armed)
    if inputs.venue_outage:
        fired.append(FiredBreaker(3, "venue_outage", "degraded", 1.0))

    # Priority 4 — USDC depeg (> reduce threshold; > flatten threshold
    # escalates). load_thresholds supplies the flatten fallback when no row
    # exists; a key absent here means the row is DISABLED — no escalation.
    th = thresholds.get("usdc_depeg_reduce")
    if th is not None and inputs.usdc_deviation_pct > th:
        flatten_th = thresholds.get("usdc_depeg_flatten")
        action = ("flatten_all"
                  if flatten_th is not None
                  and inputs.usdc_deviation_pct > flatten_th
                  else "reduce_all_50")
        fired.append(FiredBreaker(4, "usdc_depeg", action,
                                  inputs.usdc_deviation_pct))

    # Priority 5 — liquidation cascade: OI drop > 10%/1h AND funding spike.
    # Funding-spike component uses its OWN threshold (cascade_funding_spike),
    # never P6's row — disabling P6 must not disarm the cascade.
    oi_th = thresholds.get("cascade_oi_drop_pct_1h")
    cfs_th = thresholds.get("cascade_funding_spike")
    if (oi_th is not None and cfs_th is not None
            and inputs.oi_drop_pct_1h > oi_th
            and inputs.funding_rate_pct_per_hr > cfs_th):
        fired.append(FiredBreaker(5, "liquidation_cascade", "defensive",
                                  inputs.oi_drop_pct_1h))

    # Priority 6 — funding spike
    fs_th = thresholds.get("funding_spike_reduce")
    if fs_th is not None and inputs.funding_rate_pct_per_hr > fs_th:
        fired.append(FiredBreaker(6, "funding_spike", "reduce_50",
                                  inputs.funding_rate_pct_per_hr))

    # Priority 7 — per-strategy max drawdown
    th = thresholds.get("strategy_max_drawdown")
    if th is not None:
        for strategy_id in sorted(inputs.strategy_drawdown_pct):
            dd = inputs.strategy_drawdown_pct[strategy_id]
            if dd > th:
                fired.append(FiredBreaker(7, "strategy_max_dd", "retire",
                                          dd, scope=strategy_id))

    # Priority 8 — stale price per pair
    th = thresholds.get("stale_price_halt")
    if th is not None:
        for pair in sorted(inputs.price_age_seconds):
            age = inputs.price_age_seconds[pair]
            if age > th:
                fired.append(FiredBreaker(8, "stale_price", "halt_pair",
                                          age, scope=pair))

    fired.sort(key=lambda f: f.priority)
    return fired


# ---------------------------------------------------------------------------
# Compose — flow #16: highest priority governs
# ---------------------------------------------------------------------------

def compose(fired: list[FiredBreaker]) -> Decision:
    """Single governing action by priority. Breakers at the governing priority
    execute; all lower-priority (contradictory) actions are recorded only."""
    if not fired:
        return Decision(action=None, priority=None, fired=[])
    governing = min(f.priority for f in fired)
    action = None
    for f in fired:
        f.executed = f.priority == governing
        if f.executed and action is None:
            action = f.action
    return Decision(action=action, priority=governing,
                    fired=sorted(fired, key=lambda f: f.priority))


# ---------------------------------------------------------------------------
# Logging + alerts
# ---------------------------------------------------------------------------

def log_decision(conn: sqlite3.Connection, decision: Decision,
                 now: datetime) -> list[str]:
    """Write one circuit_breaker_log row per fired breaker (executed actions
    verbatim; recorded-not-executed actions prefixed) and route alerts.
    Returns event_ids in decision.fired order."""
    event_ids: list[str] = []
    for f in decision.fired:
        event_id = str(uuid.uuid4())
        action_taken = (f.action if f.executed
                        else f"recorded_not_executed:{f.action}")
        conn.execute(
            "INSERT INTO circuit_breaker_log "
            "(event_id, trigger_type, trigger_value, action_taken, triggered_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (event_id, f.trigger_type, f.trigger_value, action_taken,
             now.isoformat()),
        )
        scope = f" [{f.scope}]" if f.scope else ""
        if f.executed:
            alert("critical",
                  f"Circuit breaker P{f.priority} {f.trigger_type}{scope}: {f.action}",
                  f"trigger_value={f.trigger_value} event_id={event_id}")
        else:
            alert("warning",
                  f"Breaker P{f.priority} {f.trigger_type}{scope} recorded, "
                  f"not executed (overridden by P{decision.priority})",
                  f"trigger_value={f.trigger_value} event_id={event_id}")
        event_ids.append(event_id)
    return event_ids


def mark_resolved(conn: sqlite3.Connection, event_id: str, now: datetime,
                  resolution: str) -> None:
    """Stamp resolved_at + resolution on a circuit_breaker_log row."""
    conn.execute(
        "UPDATE circuit_breaker_log SET resolved_at = ?, resolution = ? "
        "WHERE event_id = ?",
        (now.isoformat(), resolution, event_id),
    )


# ---------------------------------------------------------------------------
# Recovery — design table, GAP-2 explicit un-trigger conditions
# ---------------------------------------------------------------------------

def _held_for(since: datetime | None, now: datetime, seconds: float) -> bool:
    return since is not None and (now - since).total_seconds() >= seconds


def check_recovery(state: BreakerState, inputs: RecoveryInputs, now: datetime,
                   thresholds: Mapping[str, float],
                   human_ack: bool = False) -> RecoveryResult:
    """Per-breaker recovery decision. Human-gated recoveries NEVER auto-resume:
    can_resume is False without an explicit human_ack even when the measured
    conditions are met. Pure given inputs — `now` is injected."""
    if state.priority == 1:
        # Human removes firm/HALT — the file removal IS the human signoff.
        gone = not inputs.halt_file.exists()
        return RecoveryResult(gone, False,
                              "HALT file removed" if gone else "HALT file present")

    if state.priority == 2:
        # Next calendar day AND human un-halt.
        next_day = now.date() > state.triggered_at.date()
        return RecoveryResult(next_day and human_ack, True,
                              f"next_calendar_day={next_day} human_ack={human_ack}")

    if state.priority == 3:
        # API healthy 1hr + human confirm.
        healthy = _held_for(inputs.venue_healthy_since, now,
                            VENUE_HEALTHY_SECONDS)
        return RecoveryResult(healthy and human_ack, True,
                              f"api_healthy_1h={healthy} human_ack={human_ack}")

    if state.priority == 4:
        # Peg within 0.5% for 4hrs + human confirm.
        stable = _held_for(inputs.usdc_within_band_since, now,
                           PEG_STABLE_SECONDS)
        return RecoveryResult(stable and human_ack, True,
                              f"peg_stable_4h={stable} human_ack={human_ack}")

    if state.priority == 5:
        # OI recovery + funding normal + 4hrs — auto.
        normal = _held_for(inputs.cascade_normal_since, now,
                           CASCADE_STABLE_SECONDS)
        return RecoveryResult(normal, False, f"cascade_normal_4h={normal}")

    if state.priority == 6:
        # Funding within 1 sigma (30d hourly) for 4hrs — auto.
        normal = _held_for(inputs.funding_within_1sigma_since, now,
                           FUNDING_STABLE_SECONDS)
        return RecoveryResult(normal, False, f"funding_within_1sigma_4h={normal}")

    if state.priority == 7:
        # No auto-recovery (dead). Re-enabling a retired strategy is an
        # operator CLI action outside the breaker system.
        return RecoveryResult(False, False, "retired — no auto-recovery (dead)")

    if state.priority == 8:
        # Fresh price received — auto.
        th = thresholds.get("stale_price_halt")
        age = inputs.price_age_seconds.get(state.scope or "", float("inf"))
        fresh = th is not None and age <= th
        return RecoveryResult(fresh, False,
                              f"price_age={age}s threshold={th}s")

    raise ValueError(f"unknown breaker priority {state.priority}")
