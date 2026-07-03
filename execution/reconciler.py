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

Episode lifecycle (board #24). A persisting mismatch is ONE episode, not a
new row + page per 5-min tick:

  - SUPERSEDE: a mismatch with an existing unresolved episode row for the
    same key updates that row's ts/sizes/delta_usd in place — a new INSERT
    happens only on an episode's first detection.
  - AUTO-RESOLVE: a later reconciliation finding matching sizes stamps the
    episode's resolved_at + resolution='auto_matched'. The strategy pause
    stays STICKY — auto_matched closes the audit episode, never un-pauses;
    only human signoff does (GAP-2).
  - ALERT-ONCE-PER-EPISODE: page on the episode's first threshold breach;
    re-page ONLY when |delta_usd| grows >2x the delta at the episode's
    last page (the baseline then moves to the new delta, so each further
    re-page needs another 2x — a persisting-but-stable drift never
    re-pages).

  The two lifecycle columns (resolution, paged_delta_usd) are added by
  ensure_episode_schema() — idempotent, column-guarded, non-destructive
  ADD COLUMNs (the execution/ratelimit.py apply_schema precedent).

get_reconciled_positions() is the Risk Engine's read path (§2b: "the Risk
Engine reads reconciled state, never raw ledger belief"). It ALWAYS queries
the exchange directly rather than reading reconciliation_log, which is an
audit trail of past runs — not a strategy-keyed table (see the schema note
below) and therefore unsafe as a live-state source.

Known schema limitation (the column itself belongs to exec-core's migration
14, in flight): reconciliation_log has no strategy_id column yet, only
`market` (and no sub_account column at all, so it cannot participate in a
SQL episode key). Episode keying does a RUNTIME column check: once
migration 14 lands strategy_id, episodes key on (strategy_id, market) and
the INSERT carries strategy_id; until then they key on market alone, so two
strategies drifting on the same market symbol would share an episode.
Callers needing live disambiguation must use get_reconciled_positions()
(keyed by strategy_id) instead of the log table.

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


# Re-page bar (board #24, lead-decided): a paged episode alerts again only
# when |delta_usd| grows to MORE than this multiple of the delta at the
# episode's last page.
REPAGE_GROWTH_FACTOR = 2.0


def _log_columns(conn: sqlite3.Connection) -> set[str]:
    return {r[1] for r in conn.execute("PRAGMA table_info(reconciliation_log)")}


def ensure_episode_schema(conn: sqlite3.Connection) -> None:
    """Idempotent, non-destructive: add the episode-lifecycle columns this
    module owns (resolution: how an episode closed; paged_delta_usd: the
    |delta_usd| at the episode's last page — the >2x re-page baseline).
    Column-guarded ADD COLUMNs only, per the migration house rules; the
    strategy_id column is exec-core's migration 14, NOT added here."""
    cols = _log_columns(conn)
    if "resolution" not in cols:
        conn.execute(
            "ALTER TABLE reconciliation_log ADD COLUMN resolution TEXT")
    if "paged_delta_usd" not in cols:
        conn.execute(
            "ALTER TABLE reconciliation_log ADD COLUMN paged_delta_usd REAL")
    conn.commit()


def _open_episode(
    conn: sqlite3.Connection,
    strategy_id: str,
    market: str,
    has_strategy_col: bool,
) -> sqlite3.Row | None:
    """The unresolved episode row for this key, or None. Keyed on
    (strategy_id, market) once migration 14's strategy_id column exists.
    TODO(migration 14): drop the market-only fallback once
    reconciliation_log.strategy_id has landed (exec-core lineage) —
    sub_account is not a column, so market alone is the only pre-14 key.
    """
    sql = ("SELECT * FROM reconciliation_log WHERE market = ? "
           "AND resolved_at IS NULL AND action != 'none'")
    params: list = [market]
    if has_strategy_col:
        sql += " AND strategy_id = ?"
        params.append(strategy_id)
    sql += " ORDER BY ts DESC LIMIT 1"
    return conn.execute(sql, params).fetchone()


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


class ExchangeStateUnreadable(RuntimeError):
    """user_state() returned a payload that cannot be read as position
    state — the assetPositions key is missing entirely, or the structure is
    malformed (board #31a). Raised ONLY by get_reconciled_positions(), the
    Risk Engine read path, where treating garbage as "flat" would blind
    every downstream exposure check. The reconcile paths
    (exchange_position_sizes) deliberately stay lenient — see the asymmetry
    note on both functions."""


def exchange_position_sizes(hl_client, address: str) -> dict[str, float]:
    """Parse HLClient.user_state() into {market: signed_size} (long
    positive, short negative). A malformed/absent payload yields {} rather
    than raising — a reconciliation run must never crash on an unexpected
    exchange response; the resulting empty exchange state legitimately
    surfaces as a full-position mismatch for every ledger-held market, and
    halt-on-mismatch is a SAFE failure there. Asymmetry (board #31a):
    get_reconciled_positions(), the Risk Engine read path, must instead
    fail LOUD (ExchangeStateUnreadable) — for the Risk Engine, an
    unreadable payload silently read as {} means "flat", which disables
    exposure checks rather than halting anything."""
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

    Episode lifecycle (#24): a market's FIRST mismatch detection INSERTs an
    episode row (paging if over threshold); a persisting mismatch SUPERSEDES
    that row in place (ts/sizes/delta_usd — no new INSERT), re-paging only
    on >2x delta growth since the episode's last page; a clean pass
    AUTO-RESOLVES the open episode (resolution='auto_matched') without
    un-pausing the strategy. Clean markets still get their 'none' audit row.
    """
    ensure_episode_schema(conn)
    has_strategy_col = "strategy_id" in _log_columns(conn)
    threshold = _drift_threshold(conn)
    ledger_sizes = ledger_position_sizes(conn, strategy_id)
    exchange_sizes = exchange_position_sizes(hl_client, sub_account)
    markets = sorted(set(ledger_sizes) | set(exchange_sizes))
    ts = (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")

    def _page(lsize, esize, market, delta_usd, repage_from=None):
        grew = (f" — grew >{REPAGE_GROWTH_FACTOR:g}x from "
                f"${repage_from:.2f} at last page" if repage_from else "")
        alert(
            "critical",
            f"position reconciliation mismatch: {strategy_id}/{market}",
            f"ledger={lsize} exchange={esize} delta=${delta_usd:.2f} "
            f"(threshold ${threshold:.2f}){grew} — strategy halted",
        )

    results = []
    for market in markets:
        lsize = ledger_sizes.get(market, 0.0)
        esize = exchange_sizes.get(market, 0.0)
        delta_size = esize - lsize
        price = price_lookup(market)
        delta_usd = abs(delta_size) * price
        episode = _open_episode(conn, strategy_id, market, has_strategy_col)

        if abs(delta_size) <= _SIZE_EPSILON:
            action = "none"
            if episode is not None:
                # AUTO-RESOLVE the episode. The pause is NOT lifted here —
                # only human signoff un-pauses (GAP-2).
                conn.execute(
                    "UPDATE reconciliation_log SET resolved_at = ?, "
                    "resolution = 'auto_matched' WHERE recon_id = ?",
                    (ts, episode["recon_id"]),
                )
            # Durable 'none' audit row for every clean reconciled market
            # (unchanged contract).
            cols = "recon_id, ts, market, ledger_size, exchange_size, " \
                   "delta_usd, action, resolved_at"
            vals: list = [uuid.uuid4().hex, ts, market, lsize, esize,
                          delta_usd, action, None]
            if has_strategy_col:
                cols += ", strategy_id"
                vals.append(strategy_id)
            conn.execute(
                f"INSERT INTO reconciliation_log ({cols}) "
                f"VALUES ({', '.join('?' for _ in vals)})", vals)
        else:
            _halt_strategy(conn, strategy_id, {
                "market": market, "delta_usd": delta_usd,
                "ledger_size": lsize, "exchange_size": esize,
            })
            if episode is None:
                # FIRST detection -> the episode's one INSERT.
                paged = delta_usd > threshold
                action = "paged" if paged else "halted_strategy"
                cols = ("recon_id, ts, market, ledger_size, exchange_size, "
                        "delta_usd, action, resolved_at, paged_delta_usd")
                vals = [uuid.uuid4().hex, ts, market, lsize, esize,
                        delta_usd, action, None,
                        delta_usd if paged else None]
                if has_strategy_col:
                    cols += ", strategy_id"
                    vals.append(strategy_id)
                conn.execute(
                    f"INSERT INTO reconciliation_log ({cols}) "
                    f"VALUES ({', '.join('?' for _ in vals)})", vals)
                if paged:
                    _page(lsize, esize, market, delta_usd)
            else:
                # SUPERSEDE in place — no new row for a persisting mismatch.
                baseline = episode["paged_delta_usd"]
                if baseline is None:
                    # Episode never paged: its first threshold crossing IS
                    # its first page.
                    paged = delta_usd > threshold
                    repage_from = None
                else:
                    paged = delta_usd > REPAGE_GROWTH_FACTOR * float(baseline)
                    repage_from = float(baseline)
                action = "paged" if paged else "halted_strategy"
                if paged:
                    conn.execute(
                        "UPDATE reconciliation_log SET ts = ?, "
                        "ledger_size = ?, exchange_size = ?, delta_usd = ?, "
                        "action = 'paged', paged_delta_usd = ? "
                        "WHERE recon_id = ?",
                        (ts, lsize, esize, delta_usd, delta_usd,
                         episode["recon_id"]),
                    )
                    _page(lsize, esize, market, delta_usd,
                          repage_from=repage_from)
                else:
                    conn.execute(
                        "UPDATE reconciliation_log SET ts = ?, "
                        "ledger_size = ?, exchange_size = ?, delta_usd = ? "
                        "WHERE recon_id = ?",
                        (ts, lsize, esize, delta_usd, episode["recon_id"]),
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

    Fail-loud (board #31a): a payload missing the assetPositions key
    entirely, or structurally malformed, raises ExchangeStateUnreadable —
    it must never be read as "flat" here, because flat disables every
    downstream exposure check. A well-formed payload whose assetPositions
    is an empty LIST is a real answer (genuinely flat) and returns {}.
    Contrast exchange_position_sizes(), which stays lenient for the
    reconcile paths where halt-on-mismatch makes {} a safe failure.
    """
    state = hl_client.user_state(sub_account)
    if not isinstance(state, dict) or "assetPositions" not in state:
        raise ExchangeStateUnreadable(
            f"get_reconciled_positions: user_state for sub_account="
            f"{sub_account!r} (strategy {strategy_id!r}) has no readable "
            f"assetPositions key (got {type(state).__name__}) — refusing to "
            "report 'flat' from an unreadable payload")
    entries = state["assetPositions"]
    if not isinstance(entries, list):
        raise ExchangeStateUnreadable(
            f"get_reconciled_positions: assetPositions for sub_account="
            f"{sub_account!r} is {type(entries).__name__}, not a list")
    out: dict[str, float] = {}
    for entry in entries:
        pos = entry.get("position") if isinstance(entry, dict) else None
        coin = pos.get("coin") if isinstance(pos, dict) else None
        szi = pos.get("szi") if isinstance(pos, dict) else None
        if coin is None or szi is None:
            raise ExchangeStateUnreadable(
                f"get_reconciled_positions: malformed assetPositions entry "
                f"for sub_account={sub_account!r}: {entry!r}")
        out[coin] = float(szi)
    return out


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
