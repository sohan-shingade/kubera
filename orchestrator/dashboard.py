"""Kubera dashboard — app factory.

Composes route blueprints, serves the operator UI and the /api surface.
Replaces dashboard_legacy.py in phases; see
docs/superpowers/specs/2026-04-24-kubera-dashboard-rebuild-design.md.
"""
from __future__ import annotations

import json
import logging
import os

from flask import Flask, jsonify, request

from orchestrator.routes import register_blueprints

log = logging.getLogger(__name__)


def _is_read_only() -> bool:
    """True when KUBERA_READ_ONLY env flag is set. In read-only mode every
    POST is rejected and templates hide action buttons. Used for public
    deploys where anonymous viewers must not be able to halt the firm,
    sign strategies live, or kill sessions.
    """
    return os.environ.get("KUBERA_READ_ONLY", "").strip().lower() in ("1", "true", "yes")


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
    read_only = _is_read_only()
    app.config["READ_ONLY"] = read_only

    @app.before_request
    def _block_writes_in_read_only():
        if not read_only:
            return None
        # Allow GETs and HEADs; block POST/PUT/DELETE/PATCH.
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        return jsonify(
            ok=False,
            error="dashboard is in read-only mode",
        ), 403

    @app.context_processor
    def _inject_read_only():
        # Templates can read `read_only` to hide action buttons.
        return {"read_only": read_only}

    @app.teardown_appcontext
    def _close_pooled_libsql(_exc):
        # End-of-request: drop the pooled libSQL HTTP client so we don't
        # leak. Per-request pooling lives in orchestrator.db.connect().
        try:
            from flask import g
            conn = getattr(g, "_kubera_libsql_conn", None)
            if conn is not None and hasattr(conn, "_force_close"):
                conn._force_close()
        except Exception:
            pass

    register_blueprints(app)
    _register_events_log_subscriber()
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, threaded=True)
