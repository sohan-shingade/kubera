"""Kubera dashboard — app factory.

Composes route blueprints, serves the operator UI and the /api surface.
Replaces dashboard_legacy.py in phases; see
docs/superpowers/specs/2026-04-24-kubera-dashboard-rebuild-design.md.
"""
from __future__ import annotations

import json
import logging

from flask import Flask

from orchestrator.routes import register_blueprints

log = logging.getLogger(__name__)


def _register_events_log_subscriber() -> None:
    """Subscribe to the event bus and append every event to events_log.

    Called once at app startup. The subscriber writes to the ledger after
    commit so ledger errors cannot roll back the source transaction.
    """
    from orchestrator import events as E
    import sys
    import importlib
    importlib.import_module("orchestrator.ledger")
    L = sys.modules["orchestrator.ledger"]

    def _write_to_events_log(event: E.Event) -> None:
        try:
            with L.ledger() as conn:
                conn.execute(
                    "INSERT INTO events_log (at, actor, type, target, payload) VALUES (?,?,?,?,?)",
                    (event.at, event.actor, event.type, event.target,
                     json.dumps(event.payload)),
                )
        except Exception:
            log.exception("events_log writer failed for event %s", event.type)

    E.subscribe(_write_to_events_log)


def create_app(*, testing: bool = False) -> Flask:
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config["TESTING"] = testing
    register_blueprints(app)
    _register_events_log_subscriber()
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, threaded=True)
