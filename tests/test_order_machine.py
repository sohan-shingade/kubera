"""Tests for execution.order_machine — order state machine core (P3-OSM-1).

Bug loop: RED first — execution/order_machine.py does not exist yet at the
time these are written. They will fail with ImportError until it lands.

Covers KUBERA_V2_DESIGN.md §2b "Live Executor: Order State Machine" + board
task #3:
  - cloid determinism: orders.cloid PK = full SHA256(strategy_id||intent_seq)
    hex (64 chars); the wire Cloid passed to the exchange client is EXACTLY
    16 bytes (0x + 32 hex) derived from the first 16 bytes of that hash.
  - persist-before-send (rule 1): the `intent` row exists in the DB before
    the exchange client's order() is ever called — proven via a recording
    fake client that checks DB state from inside its own order() call.
  - every lifecycle transition in the design's stateDiagram, and that
    illegal transitions raise + never mutate the row.
  - rejection taxonomy (rule 3): tick/lot precision -> fix_retry_once,
    post-only-would-match -> reprice_or_abort, insufficient margin ->
    abort_alert (pages), reduce-only violation -> abort_reconcile (pages).
  - idempotent replay: calling place_order twice with the same
    (strategy_id, intent_seq) never re-sends to the exchange.
  - no network calls: order_machine never imports hyperliquid or constructs
    execution.hl_client.HLClient; it only depends on the ExchangeClient
    Protocol, satisfied here by an in-memory fake.

All DB tests use temp ledgers (tmp_path); firm/ledger.db is never touched.
"""
from __future__ import annotations

import hashlib
import importlib
import sqlite3
from unittest.mock import MagicMock

import pytest

order_machine = importlib.import_module("execution.order_machine")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def conn(tmp_path):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = ledger_mod._connect(db_path)
    yield con
    con.close()


class RecordingFakeClient:
    """Fake ExchangeClient that records calls and lets a test assert DB state
    from *inside* order() — i.e. at the exact moment the client would dial
    out over the network for real."""

    def __init__(self, conn, response=None, raises=None, pre_send_hook=None):
        self.conn = conn
        self.response = response if response is not None else {
            "status": "ok",
            "response": {"data": {"statuses": [{"resting": {"oid": 555}}]}},
        }
        self.raises = raises
        self.pre_send_hook = pre_send_hook
        self.order_calls: list[dict] = []
        self.cancel_calls: list[tuple] = []
        self.query_calls: list[tuple] = []

    def order(self, market, is_buy, size, limit_px, order_type, reduce_only=False, cloid=None):
        if self.pre_send_hook is not None:
            self.pre_send_hook(cloid)
        self.order_calls.append(dict(
            market=market, is_buy=is_buy, size=size, limit_px=limit_px,
            order_type=order_type, reduce_only=reduce_only, cloid=cloid,
        ))
        if self.raises is not None:
            raise self.raises
        return self.response

    def cancel_by_cloid(self, market, cloid):
        self.cancel_calls.append((market, cloid))
        return {"status": "ok"}

    def query_order_by_cloid(self, cloid, address=None):
        self.query_calls.append((cloid, address))
        return {"status": "ok"}


def _row(conn, cloid_pk):
    r = conn.execute("SELECT * FROM orders WHERE cloid = ?", (cloid_pk,)).fetchone()
    return dict(zip([c[1] for c in conn.execute("PRAGMA table_info(orders)")], r)) if r else None


def _place(conn, client, **overrides):
    kwargs = dict(
        strategy_id="strat1", intent_seq=1, market="BTC-PERP", side="buy",
        order_type="limit", size=1.0, limit_px=50000.0,
    )
    kwargs.update(overrides)
    machine = order_machine.OrderMachine(conn, client)
    return machine, machine.place_order(**kwargs)


# ---------------------------------------------------------------------------
# Cloid determinism
# ---------------------------------------------------------------------------

def test_compute_cloid_pk_is_full_sha256_hex():
    pk = order_machine.compute_cloid_pk("strat1", 1)
    assert pk == hashlib.sha256(b"strat11").hexdigest()
    assert len(pk) == 64


def test_compute_cloid_pk_deterministic():
    assert order_machine.compute_cloid_pk("strat1", 7) == order_machine.compute_cloid_pk("strat1", 7)


def test_compute_cloid_pk_differs_by_intent_seq():
    assert order_machine.compute_cloid_pk("strat1", 1) != order_machine.compute_cloid_pk("strat1", 2)


def test_compute_cloid_pk_differs_by_strategy():
    assert order_machine.compute_cloid_pk("strat1", 1) != order_machine.compute_cloid_pk("strat2", 1)


def test_compute_wire_cloid_is_16_bytes_hex():
    pk = order_machine.compute_cloid_pk("strat1", 1)
    wire = order_machine.compute_wire_cloid(pk)
    assert wire.startswith("0x")
    assert len(wire) == 34  # "0x" + 32 hex chars = 16 bytes
    int(wire[2:], 16)  # valid hex


def test_compute_wire_cloid_is_prefix_of_full_hash():
    pk = order_machine.compute_cloid_pk("strat1", 1)
    wire = order_machine.compute_wire_cloid(pk)
    assert wire == "0x" + pk[:32]


def test_wire_cloid_is_accepted_by_hl_sdk_cloid_type():
    """The wire cloid must satisfy hyperliquid.utils.types.Cloid's own
    validation (0x + 32 hex chars) — proves interop, not just our own math."""
    from hyperliquid.utils.types import Cloid

    pk = order_machine.compute_cloid_pk("strat1", 1)
    wire = order_machine.compute_wire_cloid(pk)
    Cloid(wire)  # must not raise


# ---------------------------------------------------------------------------
# Persist-before-send (rule 1)
# ---------------------------------------------------------------------------

def test_place_order_persists_intent_row_before_client_send(conn):
    seen = {}

    def pre_send_hook(cloid_wire):
        pk = order_machine.compute_cloid_pk("strat1", 1)
        row = _row(conn, pk)
        seen["row_existed_at_send_time"] = row is not None
        seen["state_at_send_time"] = row["state"] if row else None

    client = RecordingFakeClient(conn, pre_send_hook=pre_send_hook)
    _place(conn, client)

    assert seen["row_existed_at_send_time"] is True
    assert seen["state_at_send_time"] == "sent"


def test_place_order_row_present_before_any_order_call(conn):
    """Even without the hook: after place_order returns, exactly one order()
    call happened, and the row exists — the ordering is proven by the hook
    test above; this checks the end-state contract."""
    client = RecordingFakeClient(conn)
    _, result = _place(conn, client)
    assert len(client.order_calls) == 1
    assert result["cloid"] == order_machine.compute_cloid_pk("strat1", 1)


# ---------------------------------------------------------------------------
# Happy-path transitions
# ---------------------------------------------------------------------------

def test_place_order_acked_on_resting_response(conn):
    client = RecordingFakeClient(conn, response={
        "status": "ok",
        "response": {"data": {"statuses": [{"resting": {"oid": 42}}]}},
    })
    _, result = _place(conn, client)
    assert result["state"] == "acked"
    assert result["exchange_oid"] == "42"


def test_place_order_filled_on_filled_response(conn):
    client = RecordingFakeClient(conn, response={
        "status": "ok",
        "response": {"data": {"statuses": [
            {"filled": {"oid": 99, "totalSz": "1.0", "avgPx": "50001.5"}}
        ]}},
    })
    _, result = _place(conn, client)
    assert result["state"] == "filled"
    assert result["exchange_oid"] == "99"
    assert result["filled_size"] == 1.0
    assert result["avg_fill_px"] == 50001.5


def test_place_order_wire_cloid_passed_to_client(conn):
    client = RecordingFakeClient(conn)
    _place(conn, client)
    pk = order_machine.compute_cloid_pk("strat1", 1)
    assert client.order_calls[0]["cloid"] == order_machine.compute_wire_cloid(pk)


def test_place_order_requires_limit_px(conn):
    client = RecordingFakeClient(conn)
    machine = order_machine.OrderMachine(conn, client)
    with pytest.raises(ValueError):
        machine.place_order(
            strategy_id="s", intent_seq=1, market="BTC-PERP", side="buy",
            order_type="limit", size=1.0, limit_px=None,
        )


def test_reduce_only_ioc_forces_reduce_only_true(conn):
    client = RecordingFakeClient(conn)
    _place(conn, client, order_type="reduce_only_ioc", reduce_only=False)
    assert client.order_calls[0]["reduce_only"] is True
    assert client.order_calls[0]["order_type"] == {"limit": {"tif": "Ioc"}}


# ---------------------------------------------------------------------------
# Crash / timeout -> unknown (rule 2)
# ---------------------------------------------------------------------------

def test_place_order_unknown_on_client_exception(conn):
    client = RecordingFakeClient(conn, raises=TimeoutError("no response"))
    _, result = _place(conn, client)
    assert result["state"] == "unknown"


# ---------------------------------------------------------------------------
# Idempotent replay
# ---------------------------------------------------------------------------

def test_place_order_idempotent_same_intent_never_resends(conn):
    client = RecordingFakeClient(conn)
    machine = order_machine.OrderMachine(conn, client)
    kwargs = dict(
        strategy_id="strat1", intent_seq=1, market="BTC-PERP", side="buy",
        order_type="limit", size=1.0, limit_px=50000.0,
    )
    first = machine.place_order(**kwargs)
    second = machine.place_order(**kwargs)
    assert len(client.order_calls) == 1
    assert first["cloid"] == second["cloid"]


def test_place_order_different_intent_seq_creates_new_order(conn):
    client = RecordingFakeClient(conn)
    machine = order_machine.OrderMachine(conn, client)
    kwargs = dict(
        strategy_id="strat1", market="BTC-PERP", side="buy",
        order_type="limit", size=1.0, limit_px=50000.0,
    )
    first = machine.place_order(intent_seq=1, **kwargs)
    second = machine.place_order(intent_seq=2, **kwargs)
    assert len(client.order_calls) == 2
    assert first["cloid"] != second["cloid"]


# ---------------------------------------------------------------------------
# Transition validation
# ---------------------------------------------------------------------------

def test_transition_illegal_raises(conn):
    client = RecordingFakeClient(conn, response={
        "status": "ok",
        "response": {"data": {"statuses": [
            {"filled": {"oid": 1, "totalSz": "1.0", "avgPx": "1.0"}}
        ]}},
    })
    _place(conn, client)
    pk = order_machine.compute_cloid_pk("strat1", 1)
    with pytest.raises(order_machine.IllegalTransition):
        order_machine.transition(conn, pk, "sent")


def test_transition_illegal_does_not_mutate_row(conn):
    client = RecordingFakeClient(conn, response={
        "status": "ok",
        "response": {"data": {"statuses": [
            {"filled": {"oid": 1, "totalSz": "1.0", "avgPx": "1.0"}}
        ]}},
    })
    _place(conn, client)
    pk = order_machine.compute_cloid_pk("strat1", 1)
    before = _row(conn, pk)
    with pytest.raises(order_machine.IllegalTransition):
        order_machine.transition(conn, pk, "sent")
    after = _row(conn, pk)
    assert before["state"] == after["state"] == "filled"
    assert before["updated_at"] == after["updated_at"]


@pytest.mark.parametrize("current,new", [
    ("intent", "sent"),
    ("intent", "not_found"),
    ("sent", "acked"),
    ("sent", "unknown"),
    ("acked", "filled"),
    ("acked", "partial"),
    ("acked", "cancelled"),
    ("partial", "filled"),
    ("partial", "cancelled"),
    ("unknown", "acked"),
    ("unknown", "not_found"),
    ("not_found", "sent"),
])
def test_transition_allows_design_edges(conn, current, new):
    conn.execute(
        "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
        "size, state, created_at, updated_at) VALUES "
        "('c1', 's1', 'BTC-PERP', 'buy', 'limit', 1.0, ?, 't', 't')",
        (current,),
    )
    conn.commit()
    order_machine.transition(conn, "c1", new)
    assert _row(conn, "c1")["state"] == new


@pytest.mark.parametrize("current,new", [
    ("filled", "sent"),
    ("cancelled", "sent"),
    ("intent", "acked"),
    ("acked", "sent"),
    ("unknown", "sent"),
])
def test_transition_rejects_non_design_edges(conn, current, new):
    conn.execute(
        "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
        "size, state, created_at, updated_at) VALUES "
        "('c1', 's1', 'BTC-PERP', 'buy', 'limit', 1.0, ?, 't', 't')",
        (current,),
    )
    conn.commit()
    with pytest.raises(order_machine.IllegalTransition):
        order_machine.transition(conn, "c1", new)


# ---------------------------------------------------------------------------
# Rejection taxonomy (rule 3)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("reason,expected_action", [
    ("Order has invalid tick size", "fix_retry_once"),
    ("Order has invalid lot size", "fix_retry_once"),
    ("Post only order would have immediately matched", "reprice_or_abort"),
    ("Insufficient margin to place order", "abort_alert"),
    ("Reduce only order would increase position", "abort_reconcile"),
])
def test_classify_rejection(reason, expected_action):
    assert order_machine.classify_rejection(reason) == expected_action


def test_classify_rejection_unknown_reason_defaults_to_abort_alert():
    assert order_machine.classify_rejection("some brand new exchange error") == "abort_alert"


def _reject_response(reason):
    return {"status": "ok", "response": {"data": {"statuses": [{"error": reason}]}}}


def test_rejected_order_transitions_to_cancelled(conn):
    client = RecordingFakeClient(conn, response=_reject_response("Order has invalid tick size"))
    _, result = _place(conn, client)
    assert result["state"] == "cancelled"


def test_rejected_order_reports_action(conn):
    client = RecordingFakeClient(conn, response=_reject_response("Insufficient margin to place order"))
    _, result = _place(conn, client)
    assert result["rejection_action"] == "abort_alert"


def test_reject_insufficient_margin_pages_critical(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(order_machine, "alert", lambda sev, title, body: calls.append((sev, title, body)))
    client = RecordingFakeClient(conn, response=_reject_response("Insufficient margin to place order"))
    _place(conn, client)
    assert len(calls) == 1
    assert calls[0][0] == "critical"


def test_reject_reduce_only_violation_alerts_reconcile(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(order_machine, "alert", lambda sev, title, body: calls.append((sev, title, body)))
    client = RecordingFakeClient(conn, response=_reject_response("Reduce only order would increase position"))
    _place(conn, client)
    assert len(calls) == 1
    assert "reconcile" in calls[0][2].lower()


def test_reject_post_only_alerts_warning(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(order_machine, "alert", lambda sev, title, body: calls.append((sev, title, body)))
    client = RecordingFakeClient(conn, response=_reject_response("Post only order would have immediately matched"))
    _place(conn, client)
    assert len(calls) == 1
    assert calls[0][0] == "warning"


def test_reject_tick_precision_does_not_page(conn, monkeypatch):
    """fix_retry_once is a routine, automatic corrective action — no operator
    page for something that self-heals on the caller's retry."""
    calls = []
    monkeypatch.setattr(order_machine, "alert", lambda sev, title, body: calls.append((sev, title, body)))
    client = RecordingFakeClient(conn, response=_reject_response("Order has invalid tick size"))
    _place(conn, client)
    assert calls == []


def test_top_level_err_status_treated_as_rejection(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(order_machine, "alert", lambda sev, title, body: calls.append((sev, title, body)))
    client = RecordingFakeClient(conn, response={"status": "err", "response": "Insufficient margin to place order"})
    _, result = _place(conn, client)
    assert result["state"] == "cancelled"
    assert result["rejection_action"] == "abort_alert"


# ---------------------------------------------------------------------------
# No network calls
# ---------------------------------------------------------------------------

def test_order_machine_never_imports_hyperliquid_directly():
    import sys
    # order_machine must depend only on the ExchangeClient Protocol, never
    # construct or import the real SDK client.
    assert not hasattr(order_machine, "Exchange")
    assert not hasattr(order_machine, "HLClient")


def test_exchange_client_protocol_defined_in_execution_init():
    execution_pkg = importlib.import_module("execution")
    assert hasattr(execution_pkg, "ExchangeClient")


# ---------------------------------------------------------------------------
# Module-level helpers reused by execution/resolver.py (P3-OSM-2)
# ---------------------------------------------------------------------------

def test_get_order_returns_row_as_dict(conn):
    client = RecordingFakeClient(conn)
    _place(conn, client)
    pk = order_machine.compute_cloid_pk("strat1", 1)
    row = order_machine.get_order(conn, pk)
    assert row["cloid"] == pk
    assert row["state"] == "acked"


def test_get_order_returns_none_for_missing_cloid(conn):
    assert order_machine.get_order(conn, "nonexistent") is None


def test_to_hl_order_type_is_public():
    assert order_machine.to_hl_order_type("limit") == {"limit": {"tif": "Gtc"}}
    assert order_machine.to_hl_order_type("market") == {"limit": {"tif": "Ioc"}}
    assert order_machine.to_hl_order_type("reduce_only_ioc") == {"limit": {"tif": "Ioc"}}


# ---------------------------------------------------------------------------
# Halt enforcement at the chokepoint (board #29): place_order refuses when
# the strategy is stage='paused' — the reconciler's drift-halt was advisory
# (TestnetFillSource's own pre-check was the only reader). emergency=True is
# the deadman/degraded reduce-only exemption.
# ---------------------------------------------------------------------------

def _make_strategy(conn, strategy_id="strat1", *, stage):
    conn.execute(
        "INSERT INTO agents (agent_id, role, created_at) VALUES "
        "('agent1', 'researcher', '2026-01-01T00:00:00Z')")
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, "
        "asset_class, artifact_path, status) VALUES ('sig1', 'agent1', "
        "'2026-01-01T00:00:00Z', 'crypto', '/tmp/x.py', 'approved')")
    conn.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "artifact_path, created_at) VALUES (?, 'sig1', ?, '/tmp/s.py', "
        "'2026-01-01T00:00:00Z')",
        (strategy_id, stage),
    )
    conn.commit()


def test_place_order_refuses_when_strategy_paused(conn):
    _make_strategy(conn, "strat1", stage="paused")
    client = RecordingFakeClient(conn)
    machine = order_machine.OrderMachine(conn, client)
    with pytest.raises(order_machine.StrategyPaused):
        machine.place_order(
            strategy_id="strat1", intent_seq=1, market="BTC-PERP",
            side="buy", order_type="limit", size=1.0, limit_px=50000.0,
        )
    # Refused BEFORE any persistence or send: no intent row, no client call.
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
    assert client.order_calls == []


def test_place_order_emergency_reduce_only_exempts_pause(conn):
    """The deadman/degraded flatten path must still work on a paused
    strategy — that is exactly when it runs."""
    _make_strategy(conn, "strat1", stage="paused")
    client = RecordingFakeClient(conn)
    machine = order_machine.OrderMachine(conn, client)
    row = machine.place_order(
        strategy_id="strat1", intent_seq=1, market="BTC-PERP",
        side="sell", order_type="reduce_only_ioc", size=1.0,
        limit_px=50000.0, reduce_only=True, emergency=True,
    )
    assert row["state"] == "acked"
    assert len(client.order_calls) == 1
    assert client.order_calls[0]["reduce_only"] is True


def test_place_order_emergency_requires_reduce_only(conn):
    """emergency=True is reserved for the reduce-only flatten path — it must
    never become a general pause bypass for risk-increasing orders."""
    _make_strategy(conn, "strat1", stage="paused")
    client = RecordingFakeClient(conn)
    machine = order_machine.OrderMachine(conn, client)
    with pytest.raises(ValueError):
        machine.place_order(
            strategy_id="strat1", intent_seq=1, market="BTC-PERP",
            side="buy", order_type="limit", size=1.0, limit_px=50000.0,
            emergency=True,
        )
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
    assert client.order_calls == []


def test_place_order_non_paused_stage_places_normally(conn):
    _make_strategy(conn, "strat1", stage="live_real")
    client = RecordingFakeClient(conn)
    machine, row = _place(conn, client)[0], None
    row = machine.place_order(
        strategy_id="strat1", intent_seq=2, market="BTC-PERP",
        side="buy", order_type="limit", size=1.0, limit_px=50000.0,
    )
    assert row["state"] == "acked"


def test_place_order_no_strategies_row_places_normally(conn):
    """Orders for a strategy_id with no strategies row (e.g. pre-registration
    test flows) are not treated as paused."""
    client = RecordingFakeClient(conn)
    _, row = _place(conn, client)
    assert row["state"] == "acked"
