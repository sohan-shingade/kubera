"""Tests for execution.resolver — startup order resolution + shutdown drain
(P3-OSM-2, KUBERA_V2_DESIGN.md §2b rules 1/2/4).

Bug loop: RED first — execution/resolver.py does not exist yet at the time
these are written. They will fail with ImportError until it lands.

Pre-launch-checklist scenario (board task #4): simulate kill -9 mid-'sent'
(row written, send never completed from the process's point of view) and
assert correct recovery for each of:
  - exchange-has-fill      -> filled
  - exchange-has-open-order -> acked (or partial, if the remaining size on
    the exchange is less than the original)
  - exchange-never-saw-it  -> not_found

Also covers:
  - 'intent' rows (crash before send) resolve to not_found when the
    exchange confirms absence; an unexpected exchange record for an
    'intent'-only order is a loud anomaly, not a silent transition.
  - a resolver query failure leaves the row unresolved (never blindly
    retried — rule 2's double-position-bug guard).
  - resolve_pending_orders() only touches intent/sent/unknown rows.
  - retry_not_found_once() re-sends under the SAME cloid, exactly once.
  - drain_before_shutdown() (rule 4): refuses silent success while any
    order is in 'sent' state; raises DrainTimeoutError if unresolvable.
  - install_signal_handlers(): the SIGTERM/SIGINT handler only exits after
    a successful drain, never when the drain times out.

All DB tests use temp ledgers (tmp_path); firm/ledger.db is never touched.
No test raises a real OS signal (would kill pytest) — handlers are invoked
directly as plain functions.
"""
from __future__ import annotations

import importlib

import pytest

order_machine = importlib.import_module("execution.order_machine")
resolver = importlib.import_module("execution.resolver")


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


class FakeQueryClient:
    """Fake ExchangeClient exposing only what the resolver needs:
    query_order_by_cloid (resolution) and order (retry-once). Responses are
    keyed by wire cloid so a test can script per-order behavior."""

    def __init__(self, responses=None, raises_for=None, order_responses=None, order_raises_for=None):
        self.responses = responses or {}
        self.raises_for = raises_for or set()
        self.order_responses = order_responses or {}
        self.order_raises_for = order_raises_for or set()
        self.query_calls: list[str] = []
        self.order_calls: list[dict] = []

    def query_order_by_cloid(self, cloid, address=None):
        self.query_calls.append(cloid)
        if cloid in self.raises_for:
            raise TimeoutError(f"query timed out for {cloid}")
        return self.responses[cloid]

    def order(self, market, is_buy, size, limit_px, order_type, reduce_only=False, cloid=None):
        self.order_calls.append(dict(
            market=market, is_buy=is_buy, size=size, limit_px=limit_px,
            order_type=order_type, reduce_only=reduce_only, cloid=cloid,
        ))
        if cloid in self.order_raises_for:
            raise TimeoutError(f"retry send timed out for {cloid}")
        return self.order_responses[cloid]

    def cancel_by_cloid(self, market, cloid):
        return {"status": "ok"}


def _insert_order(conn, cloid, *, strategy_id="strat1", state, market="BTC-PERP",
                   side="buy", order_type="limit", size=1.0, limit_px=50000.0):
    conn.execute(
        "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
        "size, limit_px, state, created_at, updated_at) VALUES "
        "(?,?,?,?,?,?,?,?,'t','t')",
        (cloid, strategy_id, market, side, order_type, size, limit_px, state),
    )
    conn.commit()


def _wire(pk):
    return order_machine.compute_wire_cloid(pk)


PK = order_machine.compute_cloid_pk("strat1", 1)
WIRE = _wire(PK)


# ---------------------------------------------------------------------------
# 'intent' resolution (rule 1)
# ---------------------------------------------------------------------------

def test_intent_row_confirmed_absent_becomes_not_found(conn):
    _insert_order(conn, PK, state="intent")
    client = FakeQueryClient(responses={WIRE: {"status": "unknownOid"}})
    resolver.resolve_one(conn, client, PK)
    assert order_machine.get_order(conn, PK)["state"] == "not_found"


def test_intent_row_unexpected_exchange_record_alerts_and_stays(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(resolver, "alert", lambda sev, title, body: calls.append((sev, title, body)))
    _insert_order(conn, PK, state="intent")
    client = FakeQueryClient(responses={WIRE: {
        "status": "order",
        "order": {"status": "open", "order": {"oid": 1, "sz": "1.0", "origSz": "1.0"}},
    }})
    resolver.resolve_one(conn, client, PK)
    # Structurally shouldn't happen (client.order() was never called for an
    # 'intent'-only row) — surfaced loudly, state left untouched rather than
    # guessed at.
    assert order_machine.get_order(conn, PK)["state"] == "intent"
    assert len(calls) == 1
    assert calls[0][0] == "critical"


# ---------------------------------------------------------------------------
# 'sent' resolution — the kill -9 mid-send scenario (rule 2)
# ---------------------------------------------------------------------------

def test_sent_row_exchange_never_saw_it_becomes_not_found(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(responses={WIRE: {"status": "unknownOid"}})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "not_found"


def test_sent_row_exchange_has_open_order_becomes_acked(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(responses={WIRE: {
        "status": "order",
        "order": {"status": "open", "order": {"oid": 77, "sz": "1.0", "origSz": "1.0"}},
    }})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "acked"
    assert result["exchange_oid"] == "77"


def test_sent_row_exchange_has_fill_becomes_filled(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(responses={WIRE: {
        "status": "order",
        "order": {"status": "filled", "order": {
            "oid": 88, "sz": "0.0", "origSz": "1.0", "avgPx": "50010.0",
        }},
    }})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "filled"
    assert result["exchange_oid"] == "88"
    assert result["filled_size"] == 1.0
    assert result["avg_fill_px"] == 50010.0


def test_sent_row_exchange_shows_cancelled_becomes_cancelled(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(responses={WIRE: {
        "status": "order",
        "order": {"status": "canceled", "order": {"oid": 5, "sz": "1.0", "origSz": "1.0"}},
    }})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "cancelled"


def test_sent_row_partial_fill_on_exchange_becomes_partial(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(responses={WIRE: {
        "status": "order",
        "order": {"status": "open", "order": {"oid": 9, "sz": "0.4", "origSz": "1.0"}},
    }})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "partial"
    assert result["filled_size"] == pytest.approx(0.6)


def test_sent_row_funnels_through_unknown(conn):
    """Rule 2: a bare 'sent' row found at startup is, by definition, a
    process that died before recording anything more specific — the
    resolver moves it to 'unknown' before resolving, so the intermediate
    state is itself always a legal ALLOWED_TRANSITIONS hop."""
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(raises_for={WIRE}, responses={})
    resolver.resolve_one(conn, client, PK)
    # query failed -> left unresolved, but must have passed through 'unknown'
    # (not still bare 'sent', which has no direct not_found/acked edge
    # without the funnel) -- verified indirectly via the allowed-edges test
    # in test_order_machine.py; here we just confirm it didn't blow up and
    # the row is in a legal, resolvable state.
    assert order_machine.get_order(conn, PK)["state"] == "unknown"


# ---------------------------------------------------------------------------
# 'unknown' resolution — same machinery as 'sent'
# ---------------------------------------------------------------------------

def test_unknown_row_confirmed_absent_becomes_not_found(conn):
    _insert_order(conn, PK, state="sent")
    order_machine.transition(conn, PK, "unknown")
    client = FakeQueryClient(responses={WIRE: {"status": "unknownOid"}})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "not_found"


def test_unknown_row_exchange_has_fill_becomes_filled(conn):
    _insert_order(conn, PK, state="sent")
    order_machine.transition(conn, PK, "unknown")
    client = FakeQueryClient(responses={WIRE: {
        "status": "order",
        "order": {"status": "filled", "order": {"oid": 3, "sz": "0.0", "origSz": "2.0", "avgPx": "10.0"}},
    }})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "filled"
    assert result["filled_size"] == 2.0


# ---------------------------------------------------------------------------
# Query failure -> never auto-retried (rule 2's double-position-bug guard)
# ---------------------------------------------------------------------------

def test_query_failure_on_unknown_leaves_state_unresolved(conn):
    _insert_order(conn, PK, state="sent")
    order_machine.transition(conn, PK, "unknown")
    client = FakeQueryClient(raises_for={WIRE})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "unknown"
    assert client.order_calls == []  # never falls back to re-sending


def test_query_failure_on_intent_leaves_state_as_intent(conn):
    _insert_order(conn, PK, state="intent")
    client = FakeQueryClient(raises_for={WIRE})
    result = resolver.resolve_one(conn, client, PK)
    assert result["state"] == "intent"
    assert client.order_calls == []


# ---------------------------------------------------------------------------
# resolve_pending_orders — batch entrypoint, terminal states untouched
# ---------------------------------------------------------------------------

def test_resolve_pending_orders_resolves_every_in_flight_row(conn):
    pk_intent = order_machine.compute_cloid_pk("s1", 1)
    pk_sent = order_machine.compute_cloid_pk("s1", 2)
    pk_unknown = order_machine.compute_cloid_pk("s1", 3)
    _insert_order(conn, pk_intent, strategy_id="s1", state="intent")
    _insert_order(conn, pk_sent, strategy_id="s1", state="sent")
    _insert_order(conn, pk_unknown, strategy_id="s1", state="sent")
    order_machine.transition(conn, pk_unknown, "unknown")

    client = FakeQueryClient(responses={
        _wire(pk_intent): {"status": "unknownOid"},
        _wire(pk_sent): {"status": "unknownOid"},
        _wire(pk_unknown): {"status": "unknownOid"},
    })
    results = resolver.resolve_pending_orders(conn, client)
    assert len(results) == 3
    for pk in (pk_intent, pk_sent, pk_unknown):
        assert order_machine.get_order(conn, pk)["state"] == "not_found"


def test_resolve_pending_orders_ignores_terminal_states(conn):
    pk_filled = order_machine.compute_cloid_pk("s1", 1)
    pk_acked = order_machine.compute_cloid_pk("s1", 2)
    _insert_order(conn, pk_filled, strategy_id="s1", state="sent")
    order_machine.transition(conn, pk_filled, "unknown")
    order_machine.transition(conn, pk_filled, "acked")
    order_machine.transition(conn, pk_filled, "filled", filled_size=1.0)
    _insert_order(conn, pk_acked, strategy_id="s1", state="sent")
    order_machine.transition(conn, pk_acked, "acked")

    client = FakeQueryClient(responses={})
    results = resolver.resolve_pending_orders(conn, client)
    assert results == []
    assert client.query_calls == []


# ---------------------------------------------------------------------------
# retry_not_found_once (rule 1: "optionally retry exactly once")
# ---------------------------------------------------------------------------

def test_retry_not_found_once_resends_with_same_wire_cloid(conn):
    _insert_order(conn, PK, state="intent")
    order_machine.transition(conn, PK, "not_found")
    client = FakeQueryClient(order_responses={WIRE: {
        "status": "ok",
        "response": {"data": {"statuses": [{"resting": {"oid": 1}}]}},
    }})
    result = resolver.retry_not_found_once(conn, client, PK)
    assert result["state"] == "acked"
    assert len(client.order_calls) == 1
    assert client.order_calls[0]["cloid"] == WIRE


def test_retry_not_found_once_requires_not_found_state(conn):
    _insert_order(conn, PK, state="acked")
    client = FakeQueryClient()
    with pytest.raises(order_machine.IllegalTransition):
        resolver.retry_not_found_once(conn, client, PK)


def test_retry_not_found_once_failure_becomes_unknown_and_does_not_loop(conn):
    _insert_order(conn, PK, state="intent")
    order_machine.transition(conn, PK, "not_found")
    client = FakeQueryClient(order_raises_for={WIRE})
    result = resolver.retry_not_found_once(conn, client, PK)
    assert result["state"] == "unknown"
    assert len(client.order_calls) == 1  # exactly one attempt, no internal retry loop


# ---------------------------------------------------------------------------
# drain_before_shutdown (rule 4)
# ---------------------------------------------------------------------------

def test_drain_returns_immediately_when_nothing_in_sent(conn):
    client = FakeQueryClient()
    resolver.drain_before_shutdown(conn, client, sleep_fn=lambda s: None)
    assert client.query_calls == []


def test_drain_resolves_sent_orders_then_returns(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(responses={WIRE: {"status": "unknownOid"}})
    resolver.drain_before_shutdown(conn, client, sleep_fn=lambda s: None)
    assert order_machine.get_order(conn, PK)["state"] == "not_found"


def test_drain_raises_after_max_attempts_when_unresolvable(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(raises_for={WIRE})
    with pytest.raises(resolver.DrainTimeoutError):
        resolver.drain_before_shutdown(conn, client, max_attempts=3, sleep_fn=lambda s: None)
    # still unresolved — refuses to silently mark it resolved
    assert order_machine.get_order(conn, PK)["state"] == "unknown"


def test_drain_alerts_on_timeout(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(resolver, "alert", lambda sev, title, body: calls.append((sev, title, body)))
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(raises_for={WIRE})
    with pytest.raises(resolver.DrainTimeoutError):
        resolver.drain_before_shutdown(conn, client, max_attempts=2, sleep_fn=lambda s: None)
    assert len(calls) == 1
    assert calls[0][0] == "critical"


def test_drain_sleeps_between_attempts(conn):
    _insert_order(conn, PK, state="sent")
    client = FakeQueryClient(raises_for={WIRE})
    sleeps = []
    with pytest.raises(resolver.DrainTimeoutError):
        resolver.drain_before_shutdown(conn, client, max_attempts=3, sleep_fn=sleeps.append)
    assert len(sleeps) == 3


# ---------------------------------------------------------------------------
# install_signal_handlers — refuses to exit while drain is incomplete
# ---------------------------------------------------------------------------

def test_signal_handler_exits_after_successful_drain(conn):
    exits = []
    handler = resolver.install_signal_handlers(conn, FakeQueryClient(), exit_fn=exits.append)
    handler(15, None)  # SIGTERM, no frame needed
    assert exits == [0]


def test_signal_handler_does_not_exit_when_drain_times_out(conn):
    _insert_order(conn, PK, state="sent")
    exits = []
    client = FakeQueryClient(raises_for={WIRE})
    handler = resolver.install_signal_handlers(
        conn, client, exit_fn=exits.append, max_attempts=2, sleep_fn=lambda s: None,
    )
    handler(15, None)
    assert exits == []  # refuses to exit — rule 4


# ---------------------------------------------------------------------------
# No network calls
# ---------------------------------------------------------------------------

def test_resolver_never_imports_hyperliquid_directly():
    assert not hasattr(resolver, "Exchange")
    assert not hasattr(resolver, "HLClient")
