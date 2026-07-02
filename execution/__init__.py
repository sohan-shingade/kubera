"""execution/ — Phase 3 live-trading execution layer (KUBERA_V2_DESIGN.md §2b).

`ExchangeClient` is the minimal interface order_machine.py (and resolver.py,
reconciler.py) need from a trading client: place an order carrying a client
order ID (cloid), cancel by cloid, and query order status by cloid. It is a
structural `Protocol` — `execution.hl_client.HLClient` (market-io) satisfies
it without any explicit inheritance. See PHASE3_EXIT.md E2 and board task #3.
"""
from __future__ import annotations

from typing import Any, Optional, Protocol


class ExchangeClient(Protocol):
    def order(
        self,
        market: str,
        is_buy: bool,
        size: float,
        limit_px: float,
        order_type: dict,
        reduce_only: bool = False,
        cloid: Optional[str] = None,
    ) -> Any: ...

    def cancel_by_cloid(self, market: str, cloid: str) -> Any: ...

    def query_order_by_cloid(self, cloid: str, address: Optional[str] = None) -> Any: ...
