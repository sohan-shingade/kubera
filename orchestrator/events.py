"""In-process ledger pub/sub notifier.

Every ledger mutation site calls emit() AFTER commit. The dashboard
subscribes at startup and pipes events into the SSE stream.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Any, Callable, FrozenSet

log = logging.getLogger(__name__)

EVENT_TYPES: FrozenSet[str] = frozenset({
    "transition.stage_changed",
    "signal.submitted",
    "signal.reviewed",
    "strategy.backtested",
    "session.started",
    "session.ended",
    "session.killed",
    "rejection.recorded",
    "human.signoff",
    "firm.halt",
    "firm.resume",
})

HIGH_WEIGHT_TYPES: FrozenSet[str] = frozenset({
    "human.signoff", "session.killed", "firm.halt", "firm.resume",
})


@dataclass(frozen=True)
class Event:
    type: str
    at: str                     # ISO-8601 UTC
    actor: str
    target: str
    payload: dict[str, Any]

    def is_high_weight(self) -> bool:
        if self.type in HIGH_WEIGHT_TYPES:
            return True
        return (
            self.type == "transition.stage_changed"
            and self.payload.get("new_stage") == "live_real"
        )


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[Callable[[Event], None]] = []

    def subscribe(self, fn: Callable[[Event], None]) -> Callable[[Event], None]:
        with self._lock:
            self._subs.append(fn)
        return fn

    def unsubscribe(self, fn: Callable[[Event], None]) -> None:
        with self._lock:
            try:
                self._subs.remove(fn)
            except ValueError:
                pass

    def emit(self, event: Event) -> None:
        if event.type not in EVENT_TYPES:
            raise ValueError(f"unknown event type: {event.type}")
        with self._lock:
            subs = list(self._subs)
        for fn in subs:
            try:
                fn(event)
            except Exception:
                log.exception("event subscriber raised; continuing")


_bus = EventBus()

def subscribe(fn):      return _bus.subscribe(fn)
def unsubscribe(fn):    return _bus.unsubscribe(fn)
def emit(event: Event): return _bus.emit(event)

def reset_bus_for_tests() -> None:
    global _bus
    _bus = EventBus()
