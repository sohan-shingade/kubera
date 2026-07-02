"""execution.reconciler — Position Reconciler (P3-REC).

KUBERA_V2_DESIGN.md §2b "Position Reconciliation" (audit flow #22 — "the
biggest single omission"): the DB's belief and the exchange's reality WILL
diverge (crash mid-order, missed fill event, manual intervention).
Reconciliation is the only cure. On startup (before any trading) and every
5 minutes (meant to hook into the risk_snapshot cron registered by
orchestrator.coordination.Coordination.register_cron — not wired into the
scheduler loop here, matching the current risk/monitors.py + risk/breakers.py
precedent of standalone, independently-callable modules):

  - fetch exchange positions for a strategy's isolated sub-account (an
    injected HLClient-shaped client — never a direct hl_client.py import, so
    tests never touch the network) and diff against the LEDGER's belief of
    position size. The ledger belief is derived from the `orders` table's
    filled/partial fill history (NOT `capital_allocation`, which tracks
    capital percentages, not position sizes).
  - ANY nonzero mismatch halts new orders for the strategy (strategies.stage
    = 'paused' — the same mechanism orchestrator/cli.py's `kub strategy
    pause` uses; order_machine.py, P3-OSM-1, must refuse new order placement
    once a strategy is paused) and writes a reconciliation_log row.
  - Mismatches whose |delta_usd| exceeds the seeded econ_liveness_drift_usd
    threshold ADDITIONALLY page the operator (critical alert). That's the
    same risk_limits row risk/liveness.py's position-drift check reads
    (KUBERA_V2_DESIGN.md §2b: "page operator if delta > $50 notional") —
    shared so the two never drift apart.
  - Clean match: action='none', no halt, no alert. 'none' is a first-class
    reconciliation_log outcome (per its CHECK constraint), not the absence
    of a row — every reconciled market gets a durable audit row.

get_reconciled_positions() is the Risk Engine's read path (§2b: "the Risk
Engine reads reconciled state, never raw ledger belief"). It ALWAYS queries
the exchange directly rather than reading reconciliation_log, which is an
audit trail of past runs — not a strategy-keyed table (see the schema note
below) and therefore unsafe as a live-state source.

Known schema limitation (not this module's to fix — reconciliation_log,
migration 12, is owned by exec-core): the table has no strategy_id column,
only `market`. Two different strategies holding the same market symbol in
separate isolated sub-accounts are not distinguishable from
reconciliation_log rows alone; callers needing that disambiguation must use
get_reconciled_positions() (keyed by strategy_id) instead of the log table.

Scope boundary: this module reconciles POSITIONS only. Diffing in-flight
*order* state (DB says 'sent'/'unknown' vs what the exchange actually did)
is the startup resolver's job (P3-OSM-2, owned by exec-core2) — duplicating
it here would cross an ownership boundary and double-apply order-state
transitions.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Protocol

from orchestrator.alerts import alert

# Shared with risk/liveness.py's position-drift check — one number, one
# source of truth for "what counts as an economically material mismatch"
# (KUBERA_V2_DESIGN.md §2b: "page operator if delta > $50 notional").
DRIFT_LIMIT_ID = "econ_liveness_drift_usd"

_FILLED_STATES = ("filled", "partial")

# Below this |delta_size| a mismatch is treated as float noise, not a real
# drift (e.g. summed REAL filled_size vs a parsed exchange string). Chosen
# well under any realistic minimum order lot size.
_SIZE_EPSILON = 1e-9


class ExchangeClient(Protocol):
    """Duck-typed subset of execution.hl_client.HLClient this module needs —
    a Protocol (not an import of HLClient) so tests inject a fake without
    touching the real SDK or network."""

    def user_state(self, address: str | None = None) -> dict: ...


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _drift_threshold(conn: sqlite3.Connection) -> float:
    row = conn.execute(
        "SELECT threshold FROM risk_limits WHERE limit_id = ? AND enabled = 1",
        (DRIFT_LIMIT_ID,),
    ).fetchone()
    if row is None:
        raise RuntimeError(
            f"risk_limits missing enabled '{DRIFT_LIMIT_ID}' row — ledger "
            "not seeded (orchestrator/seeds.py) or the row was disabled; "
            "reconciliation cannot run without a paging threshold")
    return float(row["threshold"])


# ---------------------------------------------------------------------------
# Ledger belief vs exchange truth
# ---------------------------------------------------------------------------

def ledger_position_sizes(
    conn: sqlite3.Connection, strategy_id: str
) -> dict[str, float]:
    """Ledger belief: net signed position size per market, summed from the
    `orders` table's filled/partial fills (buy=+, sell=-). This is the "DB
    belief" side of the diff — deliberately NOT capital_allocation, which
    tracks capital percentages, not position sizes."""
    placeholders = ", ".join("?" for _ in _FILLED_STATES)
    rows = conn.execute(
        f"SELECT market, side, filled_size FROM orders WHERE strategy_id = ? "
        f"AND state IN ({placeholders}) AND filled_size > 0",
        (strategy_id, *_FILLED_STATES),
    ).fetchall()
    sizes: dict[str, float] = {}
    for r in rows:
        signed = r["filled_size"] if r["side"] == "buy" else -r["filled_size"]
        sizes[r["market"]] = sizes.get(r["market"], 0.0) + signed
    return sizes


def exchange_position_sizes(hl_client, address: str) -> dict[str, float]:
    """Parse HLClient.user_state() into {market: signed_size} (long
    positive, short negative). A malformed/absent payload yields {} rather
    than raising — a reconciliation run must never crash on an unexpected
    exchange response; the resulting empty exchange state legitimately
    surfaces as a full-position mismatch for every ledger-held market."""
    state = hl_client.user_state(address) or {}
    out: dict[str, float] = {}
    for entry in state.get("assetPositions", []) or []:
        pos = entry.get("position", {}) if isinstance(entry, dict) else {}
        coin = pos.get("coin")
        szi = pos.get("szi")
        if coin is None or szi is None:
            continue
        out[coin] = float(szi)
    return out


# ---------------------------------------------------------------------------
# Reconciliation
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ReconciliationResult:
    strategy_id: str
    market: str
    ledger_size: float
    exchange_size: float
    delta_usd: float
    action: str  # 'none' | 'halted_strategy' | 'paged'


def _halt_strategy(conn: sqlite3.Connection, strategy_id: str, reason: dict) -> None:
    """Halt new orders for a strategy — same mechanism as the operator
    `kub strategy pause` CLI (orchestrator/cli.py cmd_strategy_pause):
    strategies.stage = 'paused'. Skips the events_log write when the
    strategy is already paused, so a persistent unresolved mismatch doesn't
    spam a fresh halt event on every 5-min cron tick."""
    cur = conn.execute(
        "UPDATE strategies SET stage = 'paused' WHERE strategy_id = ? "
        "AND stage != 'paused'",
        (strategy_id,),
    )
    if cur.rowcount == 0:
        return
    conn.execute(
        "INSERT INTO events_log (at, actor, type, target, payload) "
        "VALUES (?, 'reconciler', 'strategy_halted_reconciliation', ?, ?)",
        (_utcnow_iso(), strategy_id, json.dumps(reason)),
    )


def reconcile_strategy(
    conn: sqlite3.Connection,
    hl_client,
    *,
    strategy_id: str,
    sub_account: str,
    price_lookup: Callable[[str], float],
    now: datetime | None = None,
) -> list[ReconciliationResult]:
    """Reconcile one strategy's exchange truth vs ledger belief.

    Writes one reconciliation_log row per market that either side holds a
    position in. Halts the strategy on ANY nonzero mismatch; additionally
    pages the operator when |delta_usd| exceeds the seeded paging threshold.
    """
    threshold = _drift_threshold(conn)
    ledger_sizes = ledger_position_sizes(conn, strategy_id)
    exchange_sizes = exchange_position_sizes(hl_client, sub_account)
    markets = sorted(set(ledger_sizes) | set(exchange_sizes))
    ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")

    results = []
    for market in markets:
        lsize = ledger_sizes.get(market, 0.0)
        esize = exchange_sizes.get(market, 0.0)
        delta_size = esize - lsize
        price = price_lookup(market)
        delta_usd = abs(delta_size) * price

        if abs(delta_size) <= _SIZE_EPSILON:
            action = "none"
        else:
            _halt_strategy(conn, strategy_id, {
                "market": market, "delta_usd": delta_usd,
                "ledger_size": lsize, "exchange_size": esize,
            })
            if delta_usd > threshold:
                action = "paged"
                alert(
                    "critical",
                    f"position reconciliation mismatch: {strategy_id}/{market}",
                    f"ledger={lsize} exchange={esize} delta=${delta_usd:.2f} "
                    f"(threshold ${threshold:.2f}) — strategy halted",
                )
            else:
                action = "halted_strategy"

        conn.execute(
            "INSERT INTO reconciliation_log (recon_id, ts, market, "
            "ledger_size, exchange_size, delta_usd, action, resolved_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
            (uuid.uuid4().hex, ts, market, lsize, esize, delta_usd, action),
        )
        results.append(ReconciliationResult(
            strategy_id=strategy_id, market=market, ledger_size=lsize,
            exchange_size=esize, delta_usd=delta_usd, action=action,
        ))

    conn.commit()
    return results


def get_reconciled_positions(
    conn: sqlite3.Connection,
    hl_client,
    *,
    strategy_id: str,
    sub_account: str,
) -> dict[str, float]:
    """The Risk Engine's read path (§2b: "reads reconciled state, never raw
    ledger belief"). ALWAYS queries the exchange directly rather than
    reading reconciliation_log, so the Risk Engine can never be fooled by a
    stale log row or (per the schema note above) one belonging to a
    different strategy's sub-account holding the same market symbol.
    `conn` is accepted for interface symmetry with reconcile_strategy() and
    future callers that need it; this function itself does not read the DB.
    """
    return exchange_position_sizes(hl_client, sub_account)


# ---------------------------------------------------------------------------
# Orchestration — the 5-min ops-cron hook (startup + periodic)
# ---------------------------------------------------------------------------

def run_ops_cron(
    conn: sqlite3.Connection,
    hl_client_factory: Callable[[str], object],
    *,
    price_lookup: Callable[[str], float],
    now: datetime | None = None,
) -> dict:
    """The 5-min risk/ops-cron entrypoint (KUBERA_V2_DESIGN.md §2b: run on
    startup BEFORE any trading, and every 5 minutes thereafter). One hook,
    two consumers: position reconciliation (this module) and the P3-ELA
    economic-liveness checks (risk/liveness.py:run_liveness_checks) — the
    house pattern of a single tick feeding multiple risk consumers, per the
    paper/engine.py feed_l2_monitors precedent.

    Order matters: reconciliation runs FIRST, so run_liveness_checks'
    position-drift check sees this run's freshly-written reconciliation_log
    rows in the same tick, not one tick later.

    Not itself wired into orchestrator/scheduler.py or the honker
    `risk_snapshot` cron task (orchestrator/coordination.py
    register_cron()) — per that function's own docstring, "wiring is a
    later task" for ANY consumer, and no cron consumer exists yet for any
    risk/ module. This function is the ready-to-call hook that later
    wiring (whichever backend fires it) should invoke both at process
    startup and on the 5-minute schedule.
    """
    from risk import liveness as _liveness  # local import: execution/ and
    # risk/ have no existing import relationship; keeping it local avoids
    # introducing a module-load-time coupling between the two packages.

    reconciliation = reconcile_all(
        conn, hl_client_factory, price_lookup=price_lookup, now=now)
    liveness_breaches = _liveness.run_liveness_checks(conn, now=now)
    return {"reconciliation": reconciliation, "liveness": liveness_breaches}


def reconcile_all(
    conn: sqlite3.Connection,
    hl_client_factory: Callable[[str], object],
    *,
    price_lookup: Callable[[str], float],
    now: datetime | None = None,
) -> dict[str, list[ReconciliationResult]]:
    """Reconcile every strategy with an active sub-account.

    `hl_client_factory(sub_account) -> ExchangeClient` builds (or looks up)
    the per-signer client for that sub-account — one HLClient instance is
    meant per signer (execution/hl_client.py), so this module never holds
    more than one at a time and never constructs HLClient itself.
    """
    rows = conn.execute(
        "SELECT strategy_id, sub_account FROM capital_allocation "
        "WHERE sub_account IS NOT NULL AND status != 'deferred'"
    ).fetchall()

    results: dict[str, list[ReconciliationResult]] = {}
    for row in rows:
        strategy_id = row["strategy_id"]
        sub_account = row["sub_account"]
        hl_client = hl_client_factory(sub_account)
        results[strategy_id] = reconcile_strategy(
            conn, hl_client, strategy_id=strategy_id,
            sub_account=sub_account, price_lookup=price_lookup, now=now,
        )
    return results
