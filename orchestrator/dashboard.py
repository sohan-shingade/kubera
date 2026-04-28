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

# Process-wide guard so create_app() called twice (e.g. in tests) does not
# stack two ticker threads — that would double pipeline work.
_TICKER_STARTED = False


def _start_embedded_ticker() -> None:
    """Start a background ticker that runs scheduler.tick() every
    KUBERA_DASH_TICK_INTERVAL seconds.

    Off by default. Intended for environments without a standalone
    `python -m orchestrator.scheduler` daemon (cloud deploys, single-process
    local runs). Locally, leave the env unset and let the standalone
    scheduler stay authoritative — running both would race.

    Read-only deploys must NOT enable this (they should not spawn
    researcher/QSD sessions). The function is a no-op in that case.
    """
    global _TICKER_STARTED
    if _TICKER_STARTED:
        return
    interval_str = os.environ.get("KUBERA_DASH_TICK_INTERVAL", "").strip()
    if not interval_str:
        return
    if _is_read_only():
        log.info("Embedded ticker disabled in read-only mode")
        return
    try:
        interval = float(interval_str)
    except ValueError:
        log.warning("KUBERA_DASH_TICK_INTERVAL=%r not a number; ticker off", interval_str)
        return
    if interval <= 0:
        return

    import threading
    import time as _time
    import sys as _sys
    import importlib as _importlib

    _importlib.import_module("orchestrator.scheduler")
    SCH = _sys.modules["orchestrator.scheduler"]

    def _run():
        log.info("Embedded ticker started: interval=%ss", interval)
        while True:
            try:
                SCH.tick(mock=False)
            except Exception as e:
                log.exception("Embedded ticker: tick raised %s", e)
            _time.sleep(interval)

    threading.Thread(target=_run, daemon=True, name="kubera-embedded-ticker").start()
    _TICKER_STARTED = True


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
    _start_embedded_ticker()
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, threaded=True)
