"""Thin wrapper over hyperliquid-python-sdk for Kubera's execution layer.

Surfaces exactly what KUBERA_V2_DESIGN.md §2b needs: order (with cloid),
cancel, schedule_cancel (3-leg deadman leg 1, P3-DM), sub-account creation,
agent approval, and read-only info queries (user_state/open_orders/fills,
plus order-status lookups the startup resolver in P3-OSM-2 needs to settle
`unknown`/`sent` orders). Testnet is the constructor default per impl-plan
D-7 — callers must pass an explicit mainnet base_url to place a real order.

One HLClient instance is meant per signer (one API wallet per sub-account,
impl-plan D-3).

Nonces (impl-plan D-3): HL requires each signer's nonces to be strictly
increasing. The SDK derives its nonce internally from
`int(time.time() * 1000)` inside every signed call, with no parameter to
inject a value. NonceManager serializes signed calls per signer and, if two
calls would land in the same millisecond, blocks until the clock ticks
forward — guaranteeing monotonic nonces without reimplementing the SDK's
signing internals.

Key expiry (impl-plan D-2): HL API wallets are valid for a maximum of 180
days. `key_expires_at` is set either from an `approve_agent()` call made
through this client, or from a `key_created_at` passed at construction time
for an already-approved key — so the P3-SEC ops alert can page before an
agent key silently expires.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import eth_account
from hyperliquid.exchange import Exchange
from hyperliquid.utils.constants import TESTNET_API_URL
from hyperliquid.utils.types import Cloid

KEY_VALIDITY_DAYS = 180  # HL API wallet max validity (impl plan D-2)


class NonceManager:
    """Per-signer atomic, strictly-increasing ms-timestamp nonce guard.

    `clock_ms` is injectable (defaults to the wall clock) so tests can drive
    collisions deterministically instead of monkeypatching the global `time`
    module, which would leak into unrelated code during the patch window.
    """

    def __init__(self, clock_ms=lambda: int(time.time() * 1000)) -> None:
        self._lock = threading.Lock()
        self._last_ms = 0
        self._clock_ms = clock_ms

    @contextmanager
    def reserve(self):
        with self._lock:
            now_ms = self._clock_ms()
            while now_ms <= self._last_ms:
                now_ms = self._clock_ms()
            self._last_ms = now_ms
            yield now_ms


def _to_cloid(cloid: Optional[str]) -> Optional[Cloid]:
    if cloid is None:
        return None
    return Cloid(cloid)


class HLClient:
    def __init__(
        self,
        private_key: str,
        base_url: str = TESTNET_API_URL,
        account_address: Optional[str] = None,
        vault_address: Optional[str] = None,
        key_created_at: Optional[datetime] = None,
    ) -> None:
        self.base_url = base_url
        self.account_address = account_address
        self._wallet = eth_account.Account.from_key(private_key)
        self._exchange = Exchange(
            self._wallet,
            base_url,
            vault_address=vault_address,
            account_address=account_address,
        )
        self._nonce = NonceManager()
        self.agent_key: Optional[str] = None
        self.agent_address: Optional[str] = None
        self.key_expires_at: Optional[datetime] = (
            key_created_at + timedelta(days=KEY_VALIDITY_DAYS) if key_created_at else None
        )

    @property
    def address(self) -> str:
        return self._wallet.address

    def _query_address(self, address: Optional[str]) -> str:
        return address or self.account_address or self.address

    # -- trading (signed, nonce-guarded) ------------------------------------

    def order(
        self,
        market: str,
        is_buy: bool,
        size: float,
        limit_px: float,
        order_type: dict,
        reduce_only: bool = False,
        cloid: Optional[str] = None,
    ) -> Any:
        with self._nonce.reserve():
            return self._exchange.order(
                market,
                is_buy,
                size,
                limit_px,
                order_type,
                reduce_only=reduce_only,
                cloid=_to_cloid(cloid),
            )

    def cancel(self, market: str, oid: int) -> Any:
        with self._nonce.reserve():
            return self._exchange.cancel(market, oid)

    def cancel_by_cloid(self, market: str, cloid: str) -> Any:
        with self._nonce.reserve():
            return self._exchange.cancel_by_cloid(market, _to_cloid(cloid))

    def schedule_cancel(self, time_ms: Optional[int]) -> Any:
        with self._nonce.reserve():
            return self._exchange.schedule_cancel(time_ms)

    # -- account setup (signed, nonce-guarded) ------------------------------

    def create_sub_account(self, name: str) -> Any:
        with self._nonce.reserve():
            return self._exchange.create_sub_account(name)

    def approve_agent(self, name: Optional[str] = None) -> dict:
        with self._nonce.reserve():
            result, agent_key = self._exchange.approve_agent(name)
        agent_account = eth_account.Account.from_key(agent_key)
        approved_at = datetime.now(timezone.utc)
        self.agent_key = agent_key
        self.agent_address = agent_account.address
        self.key_expires_at = approved_at + timedelta(days=KEY_VALIDITY_DAYS)
        return {
            "result": result,
            "agent_key": agent_key,
            "agent_address": agent_account.address,
            "key_expires_at": self.key_expires_at,
        }

    # -- info queries (read-only, no nonce needed) ---------------------------

    def user_state(self, address: Optional[str] = None) -> Any:
        return self._exchange.info.user_state(self._query_address(address))

    def open_orders(self, address: Optional[str] = None) -> Any:
        return self._exchange.info.open_orders(self._query_address(address))

    def user_fills(self, address: Optional[str] = None) -> Any:
        return self._exchange.info.user_fills(self._query_address(address))

    def query_order_by_cloid(self, cloid: str, address: Optional[str] = None) -> Any:
        return self._exchange.info.query_order_by_cloid(self._query_address(address), _to_cloid(cloid))

    def query_order_by_oid(self, oid: int, address: Optional[str] = None) -> Any:
        return self._exchange.info.query_order_by_oid(self._query_address(address), oid)
