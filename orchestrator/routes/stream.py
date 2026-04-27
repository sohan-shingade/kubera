"""Server-sent events stream for the dashboard.

Per-connection queue. On connect we push a 'snapshot' event with current
pipeline counts + last 20 transitions, then stream every subsequent
ledger event via the events module. Heartbeat comment keeps intermediaries
from dropping the connection.
"""
from __future__ import annotations

import json
import queue
from dataclasses import asdict

import importlib
import sys

from flask import Blueprint, Response, stream_with_context

from orchestrator.events import subscribe, unsubscribe, Event

# orchestrator/__init__.py does `from .ledger import ledger`, which shadows
# the submodule name on the orchestrator namespace. Use sys.modules to get the
# actual orchestrator.ledger module, not the context-manager function.
importlib.import_module("orchestrator.ledger")
_ledger_mod = sys.modules["orchestrator.ledger"]

bp = Blueprint("stream", __name__)

HEARTBEAT_INTERVAL_SEC: float = 15.0


def _snapshot_payload() -> dict:
    # Use the ledger context manager from the module (respects monkeypatched LEDGER_PATH)
    with _ledger_mod.ledger() as conn:
        counts = {r["stage"]: r["count"] for r in conn.execute(
            "SELECT stage, COUNT(*) as count FROM strategies GROUP BY stage"
        )}
        # transitions table uses occurred_at (not 'at'); keep backward compat
        recent = [dict(r) for r in conn.execute(
            "SELECT * FROM transitions ORDER BY occurred_at DESC LIMIT 20"
        )]
    return {"pipeline_counts": counts, "recent_transitions": recent}


def _format_sse(event_type: str, payload: dict) -> bytes:
    data = json.dumps({"type": event_type, "payload": payload})
    return f"event: {event_type}\ndata: {data}\n\n".encode()


@bp.route("/stream/events")
def stream_events() -> Response:
    q: "queue.Queue[Event | None]" = queue.Queue(maxsize=1024)

    def on_event(ev: Event) -> None:
        try:
            q.put_nowait(ev)
        except queue.Full:
            pass  # drop rather than block the emitter

    sub = subscribe(on_event)

    @stream_with_context
    def generate():
        try:
            yield _format_sse("snapshot", _snapshot_payload())
            while True:
                try:
                    ev = q.get(timeout=HEARTBEAT_INTERVAL_SEC)
                except queue.Empty:
                    yield b": heartbeat\n\n"
                    continue
                if ev is None:
                    return
                yield _format_sse(ev.type, asdict(ev))
        finally:
            unsubscribe(sub)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
