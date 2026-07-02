"""HL websocket risk-event listener (execution/ws_listener.py, P3-WS).

KUBERA_V2_DESIGN.md §2b "Websocket Layer": subscribes the price feed
(allMids) + userFills + orderUpdates for one signer/account, sends a
ping/pong heartbeat, and reconnects with gap reconciliation.

Impl plan D-4 is the load-bearing constraint here: `userFills` re-sends an
`isSnapshot:true` history on every resubscribe (fills are recoverable —
dedupe by `tid`), but `orderUpdates`/`userEvents` have NO snapshot
semantics, so an `on_reconnect_reconcile_orders` hook fires after every
RESUBSCRIBE-following-a-RECONNECT (never on the very first connect, which is
the separate startup resolver's job — P3-OSM-2) so the caller can query REST
`open_orders` and fill the state gap before trusting further deltas.

All callbacks are injected and optional; recon-risk wires the real Phase-1
risk engine to them in P3-EDR. Signatures (posted on task board #6):
    on_price_update(data: dict) -> None            # allMids message body
    on_fill(fill: dict) -> None                     # one deduped fill dict
    on_order_update(update: dict) -> None           # one order-update dict
    on_stale_price(markets: list[str]) -> None       # no data for stale_after_seconds
    on_reconnect_reconcile_orders() -> None          # call REST open_orders + diff
Each may be sync or async (awaited if it returns an awaitable) since the
risk engine may need async DB writes.

Message shapes (channel/data envelope, subscription identifiers) follow the
public HL WS protocol as implemented by hyperliquid-python-sdk's
websocket_manager.py; exact field names inside `data` are intentionally not
over-parsed here (passed through to hooks) since they can't be verified
without a live connection, which tests must not make — P3-TFS testnet
integration is where that gets confirmed against a real capture.

No live network calls in tests: `connect_fn` is injectable (defaults to
`websockets.connect`) and replaced with a scripted fake transport.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import time
from typing import Any, Callable, Optional

import websockets
import websockets.exceptions
from hyperliquid.utils.constants import TESTNET_API_URL


class WSDisconnected(Exception):
    """Raised by a transport's recv() to signal the connection is closed.
    Caught alongside websockets.exceptions.ConnectionClosed so a scripted
    test double doesn't need to construct real websockets exceptions."""


def _ws_url(base_url: str) -> str:
    # Same transform hyperliquid-python-sdk's WebsocketManager uses:
    # http(s)://... -> ws(s)://.../ws
    return "ws" + base_url[len("http"):] + "/ws"


class WSListener:
    def __init__(
        self,
        base_url: str = TESTNET_API_URL,
        account: str = "",
        markets: Optional[list[str]] = None,
        on_price_update: Optional[Callable[[dict], Any]] = None,
        on_fill: Optional[Callable[[dict], Any]] = None,
        on_order_update: Optional[Callable[[dict], Any]] = None,
        on_stale_price: Optional[Callable[[list[str]], Any]] = None,
        on_reconnect_reconcile_orders: Optional[Callable[[], Any]] = None,
        stale_after_seconds: float = 60.0,
        ping_interval_seconds: float = 50.0,
        reconnect_delay_seconds: float = 1.0,
        connect_fn: Optional[Callable[[str], Any]] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ws_url = _ws_url(base_url)
        self._account = account
        self._markets = list(markets or [])
        self._on_price_update = on_price_update
        self._on_fill = on_fill
        self._on_order_update = on_order_update
        self._on_stale_price = on_stale_price
        self._on_reconnect_reconcile_orders = on_reconnect_reconcile_orders
        self._stale_after_seconds = stale_after_seconds
        self._ping_interval_seconds = ping_interval_seconds
        self._reconnect_delay_seconds = reconnect_delay_seconds
        # connect_fn mirrors websockets.connect's calling convention: a
        # plain (sync) callable that returns an async context manager —
        # NOT a coroutine to await before entering.
        self._connect_fn = connect_fn or websockets.connect
        self._clock = clock

        self._seen_fill_tids: set = set()
        self._last_message_at = 0.0
        self._last_ping_at = 0.0
        self._stale_alerted = False

    # -- subscriptions --------------------------------------------------

    def _subscriptions(self) -> list[dict]:
        return [
            {"type": "allMids"},
            {"type": "userFills", "user": self._account},
            {"type": "orderUpdates", "user": self._account},
        ]

    async def _subscribe_all(self, ws) -> None:
        for sub in self._subscriptions():
            await ws.send(json.dumps({"method": "subscribe", "subscription": sub}))

    # -- hook dispatch (sync or async) -----------------------------------

    async def _invoke(self, hook, *args) -> None:
        if hook is None:
            return
        result = hook(*args)
        if inspect.isawaitable(result):
            await result

    # -- message handling -------------------------------------------------

    async def _handle_message(self, raw: str) -> None:
        msg = json.loads(raw)
        channel = msg.get("channel")
        data = msg.get("data")

        if channel == "pong":
            return
        if channel == "allMids":
            await self._invoke(self._on_price_update, data)
            return
        if channel == "userFills":
            fills = (data or {}).get("fills", [])
            for fill in fills:
                tid = fill.get("tid")
                if tid is not None:
                    if tid in self._seen_fill_tids:
                        continue
                    self._seen_fill_tids.add(tid)
                await self._invoke(self._on_fill, fill)
            return
        if channel == "orderUpdates":
            updates = data if isinstance(data, list) else [data]
            for update in updates:
                await self._invoke(self._on_order_update, update)
            return

    # -- receive loop for one live connection ------------------------------

    async def _receive_loop(self, ws) -> None:
        while True:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=self._stale_after_seconds)
            except asyncio.TimeoutError:
                raw = None
            now = self._clock()

            if raw is not None:
                self._last_message_at = now
                self._stale_alerted = False
                await self._handle_message(raw)
            elif not self._stale_alerted and now - self._last_message_at >= self._stale_after_seconds:
                self._stale_alerted = True
                await self._invoke(self._on_stale_price, list(self._markets))

            if now - self._last_ping_at >= self._ping_interval_seconds:
                self._last_ping_at = now
                await ws.send(json.dumps({"method": "ping"}))

    # -- connect/reconnect loop --------------------------------------------

    async def run(self, max_iterations: Optional[int] = None) -> None:
        """Connect, subscribe, receive forever (or `max_iterations`
        connection attempts — for tests; production passes None and cancels
        the task to stop)."""
        iterations = 0
        is_first_connect = True
        while max_iterations is None or iterations < max_iterations:
            iterations += 1
            try:
                async with self._connect_fn(self._ws_url) as ws:
                    await self._subscribe_all(ws)
                    if not is_first_connect:
                        await self._invoke(self._on_reconnect_reconcile_orders)
                    is_first_connect = False
                    self._last_message_at = self._clock()
                    self._last_ping_at = self._clock()
                    self._stale_alerted = False
                    await self._receive_loop(ws)
            except (WSDisconnected, websockets.exceptions.ConnectionClosed):
                pass
            if max_iterations is None or iterations < max_iterations:
                await asyncio.sleep(self._reconnect_delay_seconds)
