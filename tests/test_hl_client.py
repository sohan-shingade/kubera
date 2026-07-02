"""Tests for execution.hl_client — Hyperliquid SDK wrapper (P3-HLC).

Bug loop: RED first — execution/hl_client.py does not exist yet at the time
these are written. They will fail with ImportError until the implementation
lands.

NO live network calls: hyperliquid.exchange.Exchange itself makes a network
call inside __init__ (it builds an Info() that fetches spot_meta/meta), so
the class is patched entirely rather than mocking individual methods on a
real instance. test_no_live_network_calls additionally proves the boundary
holds by failing any real requests.Session.request.

Covers KUBERA_V2_DESIGN.md §2b + KUBERA_V2_IMPL_PLAN.md D-2/D-3:
  - testnet is the constructor default, mainnet is opt-in
  - order/cancel/cancel_by_cloid/schedule_cancel/create_sub_account delegate
    to the SDK with the right shapes, including cloid conversion
  - approve_agent returns the agent key + key_expires_at (D-2: 180-day max
    validity, exposed for the P3-SEC ops alert)
  - info queries (user_state/open_orders/user_fills/query_order_by_*)
    default to the signer's own address, or account_address when the client
    trades on behalf of a sub-account
  - NonceManager (D-3): per-signer atomic, strictly-increasing ms-timestamp
    nonces — the SDK derives its nonce internally from the wall clock with
    no injection point, so two signed calls landing in the same millisecond
    must be serialized until the clock ticks forward, never silently reuse
    or go backwards.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

PRIVATE_KEY = "0x" + "11" * 32
CLOID = "0x" + "ab" * 16


@pytest.fixture
def mock_exchange():
    with patch("execution.hl_client.Exchange") as MockExchange:
        instance = MockExchange.return_value
        instance.order.return_value = {"status": "ok"}
        instance.cancel.return_value = {"status": "ok"}
        instance.cancel_by_cloid.return_value = {"status": "ok"}
        instance.schedule_cancel.return_value = {"status": "ok"}
        instance.create_sub_account.return_value = {"status": "ok"}
        instance.approve_agent.return_value = ({"status": "ok"}, "0x" + "22" * 32)
        instance.info = MagicMock()
        yield MockExchange, instance


@pytest.fixture
def client(mock_exchange):
    from execution.hl_client import HLClient

    return HLClient(PRIVATE_KEY)


# ---------------------------------------------------------------------------
# base URL config
# ---------------------------------------------------------------------------

def test_default_base_url_is_testnet(mock_exchange):
    from execution.hl_client import HLClient
    from hyperliquid.utils.constants import TESTNET_API_URL

    MockExchange, _ = mock_exchange
    client = HLClient(PRIVATE_KEY)
    args, _ = MockExchange.call_args
    assert args[1] == TESTNET_API_URL
    assert client.base_url == TESTNET_API_URL


def test_explicit_mainnet_base_url(mock_exchange):
    from execution.hl_client import HLClient
    from hyperliquid.utils.constants import MAINNET_API_URL

    MockExchange, _ = mock_exchange
    client = HLClient(PRIVATE_KEY, base_url=MAINNET_API_URL)
    args, _ = MockExchange.call_args
    assert args[1] == MAINNET_API_URL
    assert client.base_url == MAINNET_API_URL


# ---------------------------------------------------------------------------
# order / cancel / schedule_cancel delegation
# ---------------------------------------------------------------------------

def test_order_delegates_with_cloid(client, mock_exchange):
    _, instance = mock_exchange
    order_type = {"limit": {"tif": "Gtc"}}

    result = client.order("SOL", True, 1.5, 150.25, order_type, reduce_only=False, cloid=CLOID)

    assert result == {"status": "ok"}
    args, kwargs = instance.order.call_args
    assert args[0] == "SOL"
    assert args[1] is True
    assert args[2] == 1.5
    assert args[3] == 150.25
    assert args[4] == order_type
    assert kwargs["reduce_only"] is False
    assert str(kwargs["cloid"]) == CLOID


def test_order_without_cloid_passes_none(client, mock_exchange):
    _, instance = mock_exchange
    client.order("SOL", True, 1.0, 100.0, {"limit": {"tif": "Gtc"}})
    _, kwargs = instance.order.call_args
    assert kwargs["cloid"] is None


def test_order_with_malformed_cloid_raises(client):
    with pytest.raises(TypeError):
        client.order("SOL", True, 1.0, 100.0, {"limit": {"tif": "Gtc"}}, cloid="not-a-cloid")


def test_cancel_delegates(client, mock_exchange):
    _, instance = mock_exchange
    result = client.cancel("SOL", 42)
    assert result == {"status": "ok"}
    instance.cancel.assert_called_once_with("SOL", 42)


def test_cancel_by_cloid_delegates(client, mock_exchange):
    _, instance = mock_exchange
    client.cancel_by_cloid("SOL", CLOID)
    args, _ = instance.cancel_by_cloid.call_args
    assert args[0] == "SOL"
    assert str(args[1]) == CLOID


def test_schedule_cancel_delegates(client, mock_exchange):
    _, instance = mock_exchange
    client.schedule_cancel(1_750_000_000_000)
    instance.schedule_cancel.assert_called_once_with(1_750_000_000_000)


def test_schedule_cancel_none_unsets(client, mock_exchange):
    _, instance = mock_exchange
    client.schedule_cancel(None)
    instance.schedule_cancel.assert_called_once_with(None)


def test_create_sub_account_delegates(client, mock_exchange):
    _, instance = mock_exchange
    client.create_sub_account("strategy-042")
    instance.create_sub_account.assert_called_once_with("strategy-042")


# ---------------------------------------------------------------------------
# approve_agent + key expiry (D-2)
# ---------------------------------------------------------------------------

def test_approve_agent_sets_key_expiry(client, mock_exchange):
    _, instance = mock_exchange
    agent_priv = "0x" + "22" * 32
    instance.approve_agent.return_value = ({"status": "ok"}, agent_priv)

    before = datetime.now(timezone.utc)
    result = client.approve_agent(name="strategy-042")
    after = datetime.now(timezone.utc)

    instance.approve_agent.assert_called_once_with("strategy-042")
    assert result["agent_key"] == agent_priv
    assert client.agent_key == agent_priv
    assert client.agent_address == result["agent_address"]
    assert before + timedelta(days=180) <= result["key_expires_at"] <= after + timedelta(days=180)
    assert client.key_expires_at == result["key_expires_at"]


def test_key_expires_at_from_constructor(mock_exchange):
    from execution.hl_client import HLClient

    created = datetime(2026, 1, 1, tzinfo=timezone.utc)
    client = HLClient(PRIVATE_KEY, key_created_at=created)
    assert client.key_expires_at == created + timedelta(days=180)


def test_key_expires_at_none_by_default(client):
    assert client.key_expires_at is None


# ---------------------------------------------------------------------------
# info queries
# ---------------------------------------------------------------------------

def test_user_state_defaults_to_own_address(client, mock_exchange):
    _, instance = mock_exchange
    instance.info.user_state.return_value = {"marginSummary": {}}
    result = client.user_state()
    instance.info.user_state.assert_called_once_with(client.address)
    assert result == {"marginSummary": {}}


def test_user_state_explicit_address(client, mock_exchange):
    _, instance = mock_exchange
    client.user_state(address="0xabc")
    instance.info.user_state.assert_called_once_with("0xabc")


def test_open_orders_delegates(client, mock_exchange):
    _, instance = mock_exchange
    instance.info.open_orders.return_value = []
    result = client.open_orders()
    instance.info.open_orders.assert_called_once_with(client.address)
    assert result == []


def test_user_fills_delegates(client, mock_exchange):
    _, instance = mock_exchange
    instance.info.user_fills.return_value = []
    result = client.user_fills()
    instance.info.user_fills.assert_called_once_with(client.address)
    assert result == []


def test_query_order_by_cloid_delegates(client, mock_exchange):
    _, instance = mock_exchange
    instance.info.query_order_by_cloid.return_value = {"order": {}}
    result = client.query_order_by_cloid(CLOID)
    args, _ = instance.info.query_order_by_cloid.call_args
    assert args[0] == client.address
    assert str(args[1]) == CLOID
    assert result == {"order": {}}


def test_query_order_by_oid_delegates(client, mock_exchange):
    _, instance = mock_exchange
    instance.info.query_order_by_oid.return_value = {"order": {}}
    result = client.query_order_by_oid(999)
    instance.info.query_order_by_oid.assert_called_once_with(client.address, 999)


def test_info_queries_default_to_account_address_when_set(mock_exchange):
    from execution.hl_client import HLClient

    _, instance = mock_exchange
    client = HLClient(PRIVATE_KEY, account_address="0xsubaccount")
    client.user_state()
    instance.info.user_state.assert_called_once_with("0xsubaccount")


# ---------------------------------------------------------------------------
# NonceManager (D-3): atomic, strictly-increasing per-signer nonces
# ---------------------------------------------------------------------------

def test_nonce_manager_advances_past_same_millisecond_collision():
    from execution.hl_client import NonceManager

    # Two calls both land at 1000ms (collision); the manager must busy-wait
    # for the clock to move past the last-issued nonce rather than reuse it.
    times_ms = iter([1000, 1000, 1000, 1001])
    nm = NonceManager(clock_ms=lambda: next(times_ms))
    with nm.reserve() as n1:
        assert n1 == 1000
    with nm.reserve() as n2:
        assert n2 == 1001
    assert n2 > n1


def test_nonce_manager_never_issues_duplicate_or_decreasing_values():
    from execution.hl_client import NonceManager

    nm = NonceManager()
    seen = []
    for _ in range(20):
        with nm.reserve() as n:
            seen.append(n)
    assert len(seen) == len(set(seen)), "nonce reused"
    assert seen == sorted(seen), "nonce went backwards"


def test_nonce_manager_thread_safety():
    import threading

    from execution.hl_client import NonceManager

    nm = NonceManager()
    results = []
    lock = threading.Lock()

    def worker():
        with nm.reserve() as n:
            with lock:
                results.append(n)

    threads = [threading.Thread(target=worker) for _ in range(25)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(results) == 25
    assert len(set(results)) == 25, "concurrent callers received duplicate nonces"


def test_signed_actions_go_through_nonce_manager(client, mock_exchange):
    fake_nonce = MagicMock()
    fake_nonce.reserve.return_value.__enter__.return_value = 123
    fake_nonce.reserve.return_value.__exit__.return_value = False
    client._nonce = fake_nonce

    client.order("SOL", True, 1.0, 100.0, {"limit": {"tif": "Gtc"}})
    client.cancel("SOL", 1)
    client.cancel_by_cloid("SOL", CLOID)
    client.schedule_cancel(None)
    client.create_sub_account("s")

    assert fake_nonce.reserve.call_count == 5


# ---------------------------------------------------------------------------
# no live network calls
# ---------------------------------------------------------------------------

def test_no_live_network_calls(monkeypatch):
    def fail(*_a, **_kw):
        raise AssertionError("live network call attempted from hl_client test")

    monkeypatch.setattr("requests.Session.request", fail)

    with patch("execution.hl_client.Exchange") as MockExchange:
        instance = MockExchange.return_value
        instance.order.return_value = {}
        instance.info = MagicMock()

        from execution.hl_client import HLClient

        client = HLClient(PRIVATE_KEY)
        client.order("SOL", True, 1.0, 100.0, {"limit": {"tif": "Gtc"}})
        client.user_state()
