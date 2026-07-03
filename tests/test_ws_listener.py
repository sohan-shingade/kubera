"""Tests for execution.ws_listener — HL WS risk-event listener (P3-WS).

Bug loop: RED first — execution/ws_listener.py does not exist yet.

Covers KUBERA_V2_DESIGN.md §2b "Websocket Layer" + impl plan D-4:
  - subscribes allMids (price feed) + userFills + orderUpdates on connect
  - ping/pong heartbeat sent on the configured interval
  - userFills dedupe by tid (server re-sends isSnapshot:true history on
    resubscribe — D-4)
  - orderUpdates has NO snapshot semantics (D-4) — on RECONNECT (never on the
    very first connect, which is the separate startup-resolver's job) the
    injected on_reconnect_reconcile_orders hook must fire after resubscribe,
    proving REST backfill is triggered to fill the gap
  - no WS data for stale_after_seconds -> on_stale_price fires once per
    silence episode (debounced), resets once fresh data arrives
  - all hooks accept sync or async callables (recon-risk wires the real
    Phase-1 risk engine in P3-EDR, which may need async DB writes)

No live network calls: a FakeWSConnection test double replaces
websockets.connect via the injected connect_fn — no real socket anywhere.
"""
from __future__ import annotations

import asyncio
import json

import pytest


class FakeWSConnection:
    """Scripts one connection's lifetime as a queue of ops:
      ('msg', raw_str)   -> recv() returns raw_str
      ('close',)         -> recv() raises WSDisconnected
      ('hang',)          -> recv() blocks until cancelled (staleness tests)
      ('advance', secs)  -> advances the injected fake clock (`clock` ctor
                            kwarg, a one-element list) then continues to the
                            next op within the same recv() call — lets the
                            script drive the listener's injected clock
                            deterministically (board #23 deflake)
    Falling off the end of the script also raises WSDisconnected.
    """

    def __init__(self, script, clock: list | None = None):
        self._script = list(script)
        self._clock = clock
        self.sent: list[str] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def send(self, raw: str) -> None:
        self.sent.append(raw)

    async def recv(self) -> str:
        from execution.ws_listener import WSDisconnected

        while True:
            if not self._script:
                raise WSDisconnected("script exhausted")
            op = self._script.pop(0)
            if op[0] == "advance":
                self._clock[0] += op[1]
                continue
            if op[0] == "msg":
                return op[1]
            if op[0] == "close":
                raise WSDisconnected("scripted close")
            if op[0] == "hang":
                await asyncio.sleep(3600)
            raise AssertionError(f"unknown scripted op: {op}")


def _connect_fn_returning(*connections):
    """connect_fn double: returns each connection in order, one per call.
    Mirrors websockets.connect's calling convention — a sync callable
    returning an async context manager, not a coroutine to await first."""
    it = iter(connections)

    def _connect(_url):
        return next(it)

    return _connect


def _mids_msg(mids: dict) -> str:
    return json.dumps({"channel": "allMids", "data": {"mids": mids}})


def _fill_msg(fills: list, is_snapshot: bool = False) -> str:
    return json.dumps({"channel": "userFills", "data": {"isSnapshot": is_snapshot, "fills": fills}})


def _order_msg(update: dict) -> str:
    return json.dumps({"channel": "orderUpdates", "data": [update]})


def _make_listener(**kwargs):
    from execution.ws_listener import WSListener

    defaults = dict(
        base_url="https://api.hyperliquid-testnet.xyz",
        account="0xacct",
        markets=["SOL", "BTC"],
        reconnect_delay_seconds=0,
    )
    defaults.update(kwargs)
    return WSListener(**defaults)


# ---------------------------------------------------------------------------
# subscribe on connect
# ---------------------------------------------------------------------------

def test_subscribes_price_fills_and_order_updates_on_connect():
    conn = FakeWSConnection([("close",)])
    listener = _make_listener(connect_fn=_connect_fn_returning(conn))

    asyncio.run(listener.run(max_iterations=1))

    subs = [json.loads(s)["subscription"]["type"] for s in conn.sent if '"method": "subscribe"' in s]
    assert set(subs) == {"allMids", "userFills", "orderUpdates"}


def test_subscribe_messages_carry_account_for_user_channels():
    conn = FakeWSConnection([("close",)])
    listener = _make_listener(account="0xdeadbeef", connect_fn=_connect_fn_returning(conn))

    asyncio.run(listener.run(max_iterations=1))

    subs = [json.loads(s)["subscription"] for s in conn.sent]
    user_subs = [s for s in subs if s["type"] in ("userFills", "orderUpdates")]
    assert len(user_subs) == 2
    assert all(s["user"] == "0xdeadbeef" for s in user_subs)


# ---------------------------------------------------------------------------
# price feed
# ---------------------------------------------------------------------------

def test_price_update_hook_fires_with_mids_payload():
    received = []
    conn = FakeWSConnection([("msg", _mids_msg({"SOL": "150.5"})), ("close",)])
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        on_price_update=lambda data: received.append(data),
    )

    asyncio.run(listener.run(max_iterations=1))

    assert received == [{"mids": {"SOL": "150.5"}}]


# ---------------------------------------------------------------------------
# fills — dedupe by tid (D-4)
# ---------------------------------------------------------------------------

def test_fill_hook_fires_once_per_new_tid():
    received = []
    conn = FakeWSConnection([
        ("msg", _fill_msg([{"tid": 1, "px": "100"}, {"tid": 2, "px": "101"}])),
        ("close",),
    ])
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        on_fill=lambda f: received.append(f["tid"]),
    )

    asyncio.run(listener.run(max_iterations=1))

    assert received == [1, 2]


def test_fill_snapshot_on_resubscribe_does_not_reprocess_seen_tids():
    """userFills re-sends isSnapshot:true history on every resubscribe
    (D-4) — already-seen tids must not fire the hook again across a
    reconnect."""
    received = []
    conn1 = FakeWSConnection([("msg", _fill_msg([{"tid": 1}, {"tid": 2}])), ("close",)])
    conn2 = FakeWSConnection([
        ("msg", _fill_msg([{"tid": 1}, {"tid": 2}, {"tid": 3}], is_snapshot=True)),
        ("close",),
    ])
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn1, conn2),
        on_fill=lambda f: received.append(f["tid"]),
    )

    asyncio.run(listener.run(max_iterations=2))

    assert received == [1, 2, 3]


# ---------------------------------------------------------------------------
# order updates — NO snapshot semantics (D-4): reconnect must reconcile
# ---------------------------------------------------------------------------

def test_order_update_hook_fires_per_update():
    received = []
    conn = FakeWSConnection([("msg", _order_msg({"oid": 7, "status": "open"})), ("close",)])
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        on_order_update=lambda u: received.append(u),
    )

    asyncio.run(listener.run(max_iterations=1))

    assert received == [{"oid": 7, "status": "open"}]


def test_reconcile_hook_not_called_on_first_connect():
    calls = []
    conn = FakeWSConnection([("close",)])
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        on_reconnect_reconcile_orders=lambda: calls.append(1),
    )

    asyncio.run(listener.run(max_iterations=1))

    assert calls == []


def test_reconcile_hook_fires_after_resubscribe_on_reconnect():
    """The core D-4 proof: orderUpdates has no snapshot semantics, so a
    reconnect must trigger a REST reconciliation (injected hook) — and it
    must happen AFTER resubscribing, not before."""
    calls = []
    conn1 = FakeWSConnection([("close",)])
    conn2 = FakeWSConnection([("close",)])

    def reconcile():
        # At the moment reconcile fires, conn2 must already be subscribed.
        assert any('"method": "subscribe"' in s for s in conn2.sent)
        calls.append(1)

    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn1, conn2),
        on_reconnect_reconcile_orders=reconcile,
    )

    asyncio.run(listener.run(max_iterations=2))

    assert calls == [1]


def test_reconcile_hook_supports_async_callable():
    calls = []

    async def reconcile():
        calls.append(1)

    conn1 = FakeWSConnection([("close",)])
    conn2 = FakeWSConnection([("close",)])
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn1, conn2),
        on_reconnect_reconcile_orders=reconcile,
    )

    asyncio.run(listener.run(max_iterations=2))

    assert calls == [1]


# ---------------------------------------------------------------------------
# ping/pong heartbeat
# ---------------------------------------------------------------------------

def test_pong_message_does_not_trigger_any_hook():
    received = []
    conn = FakeWSConnection([
        ("msg", json.dumps({"channel": "pong"})),
        ("close",),
    ])
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        on_price_update=lambda d: received.append(d),
        on_fill=lambda f: received.append(f),
        on_order_update=lambda u: received.append(u),
    )

    asyncio.run(listener.run(max_iterations=1))

    assert received == []


def test_ping_sent_after_interval_elapses():
    clock = [0.0]

    def fake_clock():
        return clock[0]

    conn = FakeWSConnection([
        ("msg", _mids_msg({"SOL": "1"})),
        ("msg", _mids_msg({"SOL": "2"})),
        ("close",),
    ])

    # Advance the fake clock a lot between messages so the ping interval
    # elapses without needing any real sleep.
    real_recv = conn.recv

    async def recv_and_advance():
        clock[0] += 100
        return await real_recv()

    conn.recv = recv_and_advance

    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        ping_interval_seconds=50,
        clock=fake_clock,
    )

    asyncio.run(listener.run(max_iterations=1))

    pings = [s for s in conn.sent if json.loads(s).get("method") == "ping"]
    assert len(pings) >= 1


# ---------------------------------------------------------------------------
# staleness (no WS data > stale_after_seconds)
# ---------------------------------------------------------------------------

def test_stale_price_hook_fires_on_silence_and_is_debounced():
    """Silence past stale_after fires the hook exactly once — a second
    silent poll while already stale is debounced. Deflaked (board #23, same
    mechanism as the reset test below): the fire decision reads only the
    injected clock, advanced by scripted ('advance', s) ops; wait_for's real
    timeout merely breaks each hang (poll cadence) and never influences
    whether the hook fires. Two hang ops = two timeout polls, so the
    debounce is genuinely exercised across polls."""
    stale_calls = []
    clock = [1000.0]
    conn = FakeWSConnection([
        ("advance", 100), ("hang",),
        ("advance", 100), ("hang",),
        ("close",),
    ], clock=clock)
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        markets=["SOL", "BTC"],
        stale_after_seconds=0.02,
        clock=lambda: clock[0],
        on_stale_price=lambda markets: stale_calls.append(list(markets)),
    )

    asyncio.run(listener.run(max_iterations=1))

    assert stale_calls == [["SOL", "BTC"]]


def test_stale_price_resets_after_fresh_message():
    """After firing once, a subsequent live message must clear the debounce
    so a LATER silence period fires the hook again.

    Deflaked (board #23): the previous version left the listener on its
    default wall clock, so the fire decision compared two INDEPENDENTLY
    sampled real-time sources at the exact stale_after boundary —
    asyncio.wait_for's loop timer decided WHEN a timeout iteration happened,
    and time.monotonic() subtraction decided WHETHER `now - last_message_at
    >= stale_after_seconds` fired the hook. The expected count of 2 held
    only while both samplers agreed within the 0.02s threshold; under
    full-suite load (scheduler jitter / timer coalescing) the decision clock
    could lag the loop timer and a fire was silently missed (observed at the
    906-test run; reproduced deterministically by injecting a frozen clock —
    the limit case of that skew — which yielded 0 fires).

    Now the script drives the injected clock explicitly (house convention —
    risk/ tests inject `now=`): ('advance', 100) ops move the only clock the
    fire decision reads, with a 100s-vs-0.02s margin, so no real-time
    measurement can change the outcome. wait_for's real timeout serves only
    to break each hang op."""
    stale_calls = []
    clock = [1000.0]
    conn = FakeWSConnection([
        ("advance", 100), ("hang",),
        ("msg", _mids_msg({"SOL": "1"})),
        ("advance", 100), ("hang",),
        ("close",),
    ], clock=clock)
    listener = _make_listener(
        connect_fn=_connect_fn_returning(conn),
        markets=["SOL"],
        stale_after_seconds=0.02,
        clock=lambda: clock[0],
        on_stale_price=lambda markets: stale_calls.append(list(markets)),
    )

    asyncio.run(listener.run(max_iterations=1))

    assert stale_calls == [["SOL"], ["SOL"]]
