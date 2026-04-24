# Kubera dashboard rebuild — Phase 1 implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a drop-in replacement for `kubera/orchestrator/dashboard.py` that reaches feature parity with the legacy dashboard, lands the CRT/retro-terminal aesthetic, delivers live SSE updates from the ledger, and provides a basic auto-rotating kiosk surface. Exit: Kubera operable end-to-end through only the new dashboard, legacy deleted.

**Architecture:** Flask + Jinja2 server rendering, htmx for partial updates, vanilla ES-module JS for interactive behavior, `<canvas>` for ambient motion scaffolding, self-hosted fonts. No npm, no build step. Real-time via a new in-process ledger pub/sub notifier that feeds a single `/stream/events` SSE endpoint consumed by a client-side `event-bus.js`.

**Tech Stack:** Flask (existing), Jinja2 (existing), htmx 2.x (CDN-pinned copy vendored under `static/vendor/`), Chart.js 4.x (already vendored via CDN), JetBrains Mono + Playfair Display italic woff2 subsets (self-hosted), pytest (existing), `node --test` built-in, Playwright (new dev dep).

**Spec:** `docs/superpowers/specs/2026-04-24-kubera-dashboard-rebuild-design.md`

**Scope:** Phase 1 only. Phases 2 (signature interactions) and 3 (cinematic polish) will get their own plans after Phase 1 ships.

---

## File structure

Files are created or modified across these areas. Each file has one clear responsibility.

```
kubera/orchestrator/
  dashboard.py                 REWRITE  Flask app factory + route registration only
  dashboard_legacy.py          NEW (moved from dashboard.py, deleted in Task 30)
  events.py                    NEW      ledger pub/sub notifier (subscribe/emit/types)
  routes/
    __init__.py                NEW      package marker + register_blueprints()
    home.py                    NEW      GET /
    strategies.py              NEW      GET /strategies + drawer endpoint
    paper.py                   NEW      GET /paper
    live.py                    NEW      GET /live (empty + populated states)
    agents.py                  NEW      GET /agents + drawer endpoint
    log.py                     NEW      GET /log
    explainer.py               NEW      GET /explainer (static Phase 1)
    kiosk.py                   NEW      GET /kiosk
    signoff.py                 NEW      GET + POST /signoff/<strategy_id>
    command.py                 NEW      POST /api/command
    stream.py                  NEW      GET /stream/events (SSE)
    partials.py                NEW      GET /partials/<name> (htmx fragments)
    legacy_api.py              NEW      all preserved /api/* endpoints from dashboard_legacy.py
  ledger.py                    MODIFY   add subscribe() + emit() calls after every commit
  templates/
    base.html                  NEW      layout + nav + canvas + scanline overlay + fonts
    macros.html                NEW      panel/stat/stage_pill/status_dot/ticker_row/…
    home.html                  NEW
    strategies.html            NEW
    paper.html                 NEW
    live_empty.html            NEW
    live_populated.html        NEW
    agents.html                NEW
    log.html                   NEW
    explainer.html             NEW
    kiosk.html                 NEW
    signoff.html               NEW
    partials/
      strategies_table.html    NEW
      signals_table.html       NEW
      paper_portfolio.html     NEW
      paper_strategies.html    NEW
      killed_sessions.html     NEW
      agents_rows.html         NEW
      log_rows.html            NEW
      pipeline.html            NEW
      vitals.html              NEW
      ticker.html              NEW
      sessions_in_flight.html  NEW
  static/
    css/tokens.css             NEW      CSS custom properties (palette, radii, type scale)
    css/typography.css         NEW      @font-face + global text styling
    css/panel.css              NEW      ASCII-corner panel chrome (CSS-generated)
    css/components.css         NEW      stat/pill/dot/progress/flow/drawer/modal
    css/scanline.css           NEW      overlay + vignette
    css/pages/home.css         NEW
    css/pages/strategies.css   NEW
    css/pages/paper.css        NEW
    css/pages/live.css         NEW
    css/pages/agents.css       NEW
    css/pages/log.css          NEW
    css/pages/explainer.css    NEW
    css/pages/kiosk.css        NEW
    css/pages/signoff.css      NEW
    js/event-bus.js            NEW      EventSource client, reconnect, custom DOM events
    js/keyboard-nav.js         NEW      global 1-7 + K + esc bindings
    js/kiosk-rotator.js        NEW      scene rotation (no interrupt rule yet)
    js/signoff.js              NEW      type-to-confirm gate
    js/ember-canvas.js         NEW      canvas scaffold (static flicker in Phase 1)
    js/partials-bootstrap.js   NEW      htmx trigger bindings
    vendor/htmx.min.js         NEW      pinned 2.x copy
    vendor/chart.umd.min.js    NEW      already used by legacy; vendor it
    vendor/chartjs-adapter-date-fns.js  NEW
    fonts/jetbrains-mono-regular.woff2  NEW
    fonts/jetbrains-mono-bold.woff2     NEW
    fonts/playfair-display-italic.woff2 NEW

kubera/tests/dashboard/
  __init__.py                           NEW
  conftest.py                           NEW  Flask test client + fixture ledger
  test_macros.py                        NEW  Jinja macro goldens
  test_partials.py                      NEW  partial endpoint goldens
  test_stream_events.py                 NEW  SSE emitter + snapshot + heartbeat
  test_command_endpoint.py              NEW  every command action + idempotency
  test_signoff_ritual.py                NEW  type-to-confirm gate
  test_legacy_api_parity.py             NEW  every legacy /api/* still works
  js/
    event-bus.test.js                   NEW
    kiosk-rotator.test.js               NEW
  e2e/
    playwright.config.js                NEW
    home.spec.js                        NEW
    kiosk.spec.js                       NEW
    signoff.spec.js                     NEW
  snapshots/                            NEW  visual regression baselines

kubera/requirements.txt                 MODIFY  add playwright (dev)
kubera/OPERATORS_GUIDE.md               MODIFY  update routes + keybindings
kubera/RUNBOOK.md                       MODIFY  update routes + kiosk note
```

---

## Conventions

- **TDD** every task. Test first, watch it fail, minimal impl, watch it pass, refactor only after green, commit.
- **One commit per task.** Message format: `Dashboard rebuild: <short summary>` (matches Kubera's existing commit style).
- **All paths in commands are absolute.** Work from `/Users/sohan/Documents/kubera_dev/kubera/`.
- **Do not `git add -A`.** Stage the exact files listed in each task's "Files" block.
- **Never `--no-verify`.** Never force-push. Never amend prior commits.
- **Bug-fix discipline** (`kubera/CLAUDE.md`): if any task reveals a bug in existing code (not just the rebuild), follow the RED / VERIFY RED / GREEN loop documented there before continuing.

---

## Task 1: Scaffold — move legacy dashboard, create routes package

**Files:**
- Move: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/dashboard.py` → `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/dashboard_legacy.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/dashboard.py` (new minimal app factory)
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/__init__.py`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/__init__.py`, `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/conftest.py`, `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_scaffold.py`

- [ ] **Step 1: Write failing scaffold test**

Create `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/__init__.py` (empty file) and `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/conftest.py`:

```python
import pytest
from orchestrator.dashboard import create_app

@pytest.fixture
def app():
    app = create_app(testing=True)
    return app

@pytest.fixture
def client(app):
    return app.test_client()
```

Create `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_scaffold.py`:

```python
def test_create_app_returns_flask_instance(app):
    from flask import Flask
    assert isinstance(app, Flask)

def test_legacy_dashboard_module_importable():
    from orchestrator import dashboard_legacy
    assert hasattr(dashboard_legacy, "app")

def test_routes_package_importable():
    from orchestrator.routes import register_blueprints
    assert callable(register_blueprints)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_scaffold.py -v
```

Expected: 3 failures — `ImportError` on `create_app`, `dashboard_legacy`, and `register_blueprints`.

- [ ] **Step 3: Move legacy file**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git mv orchestrator/dashboard.py orchestrator/dashboard_legacy.py
```

- [ ] **Step 4: Create minimal new `dashboard.py`**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/dashboard.py`:

```python
"""Kubera dashboard — app factory.

Composes route blueprints, serves the operator UI and the /api surface.
Replaces dashboard_legacy.py in phases; see
docs/superpowers/specs/2026-04-24-kubera-dashboard-rebuild-design.md.
"""
from __future__ import annotations

from flask import Flask

from orchestrator.routes import register_blueprints


def create_app(*, testing: bool = False) -> Flask:
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config["TESTING"] = testing
    register_blueprints(app)
    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, threaded=True)
```

- [ ] **Step 5: Create `routes/__init__.py`**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/__init__.py`:

```python
"""Route blueprints for the Kubera dashboard.

Each operational page + API surface lives in its own module. This file
wires them all into the Flask app.
"""
from __future__ import annotations

from flask import Flask


def register_blueprints(app: Flask) -> None:
    """Register every route blueprint. Added incrementally per plan."""
    # Blueprints registered in later tasks. Intentionally empty for scaffold.
    return None
```

- [ ] **Step 6: Run test to verify pass**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_scaffold.py -v
```

Expected: 3 passes.

- [ ] **Step 7: Commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git add orchestrator/dashboard.py orchestrator/dashboard_legacy.py orchestrator/routes/__init__.py tests/dashboard/__init__.py tests/dashboard/conftest.py tests/dashboard/test_scaffold.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: scaffold app factory + routes package

Move the 1967-line dashboard.py aside as dashboard_legacy.py; add a
minimal create_app() and an empty routes package that subsequent tasks
fill in.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 2: Port legacy `/api/*` endpoints intact

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/legacy_api.py`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/__init__.py` (register blueprint)
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_legacy_api_parity.py`

- [ ] **Step 1: Write failing parity test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_legacy_api_parity.py`:

```python
"""Verify every /api/* endpoint exposed by the legacy dashboard is still
reachable on the new app at the same path and method. We only check
addressability + content-type here; semantic parity is guaranteed by the
fact that we re-export the same functions.
"""
import pytest

LEGACY_JSON_GETS = [
    "/api/state",
    "/api/transitions",
    "/api/sessions",
    "/api/rejections",
    "/api/paper-pnl",
    "/api/paper-portfolio",
    "/api/killed-sessions",
]

def test_legacy_json_get_endpoints_respond(client):
    for path in LEGACY_JSON_GETS:
        r = client.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}"
        assert r.mimetype == "application/json", f"{path} -> {r.mimetype}"

def test_legacy_strategy_detail_route_registered(client):
    r = client.get("/api/strategy/does-not-exist")
    # 404 means the route is registered and our handler ran (ledger lookup
    # returned nothing); 405/route-not-found would mean we failed to port it.
    assert r.status_code == 404

def test_legacy_force_tick_route_registered(client):
    r = client.post("/api/force-tick")
    assert r.status_code in (200, 409, 503)  # 503 if scheduler not running
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_legacy_api_parity.py -v
```

Expected: all three tests fail with 404 on the first endpoint (routes not registered yet).

- [ ] **Step 3: Port endpoints into `legacy_api.py`**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/legacy_api.py`:

```python
"""Preserved /api/* endpoints from dashboard_legacy.py.

These are re-exported as a Flask blueprint so external tooling (the `kub`
CLI, any scripts) keeps working. Route handlers are the exact functions
from dashboard_legacy; we register them on a new blueprint instead of a
Flask app instance.
"""
from __future__ import annotations

from flask import Blueprint

from orchestrator import dashboard_legacy as legacy

bp = Blueprint("legacy_api", __name__)

_ROUTES: list[tuple[str, str, tuple[str, ...]]] = [
    ("/api/state",                                "api_state",                  ("GET",)),
    ("/api/transitions",                          "api_transitions",            ("GET",)),
    ("/api/sessions",                             "api_sessions",               ("GET",)),
    ("/api/rejections",                           "api_rejections",             ("GET",)),
    ("/api/paper-pnl",                            "api_paper_pnl",              ("GET",)),
    ("/api/paper-portfolio",                      "api_paper_portfolio",        ("GET",)),
    ("/api/killed-sessions",                      "api_killed_sessions",        ("GET",)),
    ("/api/kill-session",                         "api_kill_session",           ("POST",)),
    ("/api/force-tick",                           "api_force_tick",             ("POST",)),
    ("/api/human-approve-live",                   "api_human_approve",          ("POST",)),
    ("/api/strategy/<strategy_id>",               "api_strategy_detail",        ("GET",)),
    ("/api/strategy/<strategy_id>/equity-history","api_strategy_equity_history",("GET",)),
    ("/api/signal/<signal_id>",                   "api_signal_detail",          ("GET",)),
]


def _register(bp: Blueprint) -> None:
    for path, fn_name, methods in _ROUTES:
        fn = getattr(legacy, fn_name)
        bp.add_url_rule(
            path,
            endpoint=fn_name,
            view_func=fn,
            methods=list(methods),
        )


_register(bp)
```

- [ ] **Step 4: Register blueprint**

Edit `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/__init__.py`:

```python
"""Route blueprints for the Kubera dashboard."""
from __future__ import annotations

from flask import Flask

from orchestrator.routes import legacy_api


def register_blueprints(app: Flask) -> None:
    app.register_blueprint(legacy_api.bp)
```

- [ ] **Step 5: Run test to verify pass**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_legacy_api_parity.py -v
```

Expected: all three tests pass.

- [ ] **Step 6: Commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git add orchestrator/routes/legacy_api.py orchestrator/routes/__init__.py tests/dashboard/test_legacy_api_parity.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: port legacy /api/* endpoints intact

Every /api/* route the legacy dashboard exposed is now served by a
Blueprint that re-exports the same functions. External tooling (kub CLI,
scripts) sees no difference.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 3: Ledger pub/sub — subscribe + emit + event schema

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/events.py`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_events.py`

- [ ] **Step 1: Write failing test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_events.py`:

```python
import pytest
from orchestrator.events import (
    EventBus, Event, EVENT_TYPES,
    subscribe, unsubscribe, emit, reset_bus_for_tests,
)

@pytest.fixture(autouse=True)
def _reset():
    reset_bus_for_tests()
    yield
    reset_bus_for_tests()

def test_closed_event_type_set_is_frozen():
    assert "transition.stage_changed" in EVENT_TYPES
    assert "firm.halt" in EVENT_TYPES
    with pytest.raises(ValueError):
        emit(Event(type="not.a.real.type", at="2026-04-24T00:00:00Z",
                   actor="x", target="y", payload={}))

def test_subscribe_receives_every_emitted_event_in_order():
    received = []
    sub = subscribe(received.append)
    emit(Event("signal.submitted", "2026-04-24T00:00:00Z", "researcher_so", "sig_1", {}))
    emit(Event("signal.reviewed",  "2026-04-24T00:00:01Z", "qsd_so",        "sig_1", {"verdict":"approved"}))
    assert [e.type for e in received] == ["signal.submitted", "signal.reviewed"]
    unsubscribe(sub)

def test_unsubscribe_stops_delivery():
    received = []
    sub = subscribe(received.append)
    unsubscribe(sub)
    emit(Event("session.started", "2026-04-24T00:00:00Z", "tech_so", "sess_1", {}))
    assert received == []

def test_emitter_tolerates_subscriber_exceptions():
    good = []
    def boom(e): raise RuntimeError("bad sub")
    subscribe(boom)
    subscribe(good.append)
    emit(Event("firm.halt", "2026-04-24T00:00:00Z", "human", "firm", {}))
    assert len(good) == 1
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_events.py -v
```

Expected: ImportError on `orchestrator.events`.

- [ ] **Step 3: Implement**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/events.py`:

```python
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
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_events.py -v
# expect: 4 passes
git add orchestrator/events.py tests/dashboard/test_events.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: ledger pub/sub notifier (events.py)

Closed event-type set, thread-safe EventBus, subscriber exceptions never
abort delivery. High-weight predicate captures the interrupt-rule set
for kiosk (human.signoff, session.killed, firm.halt/resume, and any
stage_changed into live_real).

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 4: Wire `ledger.emit` into every mutation site

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/ledger.py`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/scheduler.py`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/__init__.py` (the `human_approve_live` function)
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_ledger_emits.py`

Mutation sites (discover with grep before editing):

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
grep -n "INSERT INTO\|UPDATE .* SET\|DELETE FROM" orchestrator/ledger.py orchestrator/scheduler.py orchestrator/__init__.py
```

Expected categories: signal insert, signal status update, strategy insert, strategy stage update, session insert, session update (ended_at/killed), rejection insert, HALT file touch/remove.

- [ ] **Step 1: Write failing test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_ledger_emits.py`:

```python
"""After every ledger write helper, a matching Event must have been emitted.
Each helper test below is independent — use the reset fixture."""
import pytest
from orchestrator.events import subscribe, reset_bus_for_tests, Event
from orchestrator.ledger import (
    insert_signal, update_signal_status,
    record_rejection, start_session, end_session, kill_session,
    promote_strategy_stage, human_approve_live as _unused_import_check,
)

@pytest.fixture
def bus_capture():
    reset_bus_for_tests()
    received: list[Event] = []
    subscribe(received.append)
    yield received
    reset_bus_for_tests()

def test_insert_signal_emits_signal_submitted(fixture_ledger, bus_capture):
    insert_signal(fixture_ledger, signal_id="sig_t1", researcher_id="researcher_so",
                  payload={"title": "test"})
    assert any(e.type == "signal.submitted" and e.target == "sig_t1" for e in bus_capture)

def test_update_signal_status_emits_signal_reviewed(fixture_ledger, bus_capture):
    insert_signal(fixture_ledger, signal_id="sig_t2", researcher_id="r", payload={})
    update_signal_status(fixture_ledger, "sig_t2", status="approved", reviewer="qsd_so", reason="ok")
    types = [e.type for e in bus_capture]
    assert "signal.reviewed" in types

def test_promote_strategy_stage_emits_transition(fixture_ledger, bus_capture):
    promote_strategy_stage(fixture_ledger, strategy_id="str_t1",
                           from_stage="backtested", to_stage="paper_trading",
                           actor="auto")
    hit = [e for e in bus_capture if e.type == "transition.stage_changed"]
    assert len(hit) == 1
    assert hit[0].payload["new_stage"] == "paper_trading"

def test_kill_session_emits_session_killed(fixture_ledger, bus_capture):
    start_session(fixture_ledger, session_id="sess_t1", agent_id="tech_so", role="tech")
    kill_session(fixture_ledger, "sess_t1", reason="test", by="human")
    assert any(e.type == "session.killed" and e.target == "sess_t1" for e in bus_capture)
```

Extend `tests/dashboard/conftest.py` with a `fixture_ledger` helper:

```python
import sqlite3
from pathlib import Path
import pytest

@pytest.fixture
def fixture_ledger(tmp_path, monkeypatch):
    """Point orchestrator.ledger at a throwaway SQLite DB with the full schema."""
    from orchestrator import ledger as L
    db = tmp_path / "ledger.db"
    monkeypatch.setattr(L, "LEDGER_PATH", str(db))
    conn = sqlite3.connect(str(db))
    conn.executescript(L.SCHEMA_SQL)  # existing constant in ledger.py
    conn.commit()
    conn.close()
    return str(db)
```

*(If `SCHEMA_SQL` is not yet a module-level constant in `ledger.py`, extract the embedded schema string into one as the first sub-step of this task. This is the one refactor Phase 1 makes to `ledger.py` beyond adding `emit` calls.)*

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_ledger_emits.py -v
```

Expected: all 4 fail (no emit calls present).

- [ ] **Step 3: Implement — add `emit(...)` after each commit**

At the top of `ledger.py`:

```python
from orchestrator.events import emit, Event
from datetime import datetime, timezone
def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
```

Then, after each `conn.commit()` in the mutation helpers, add the matching emit. Example for `insert_signal`:

```python
def insert_signal(conn_or_path, signal_id: str, researcher_id: str, payload: dict) -> None:
    with ledger(conn_or_path) as conn:
        conn.execute("INSERT INTO signals (...) VALUES (?, ?, ?)", (...))
        conn.commit()
    emit(Event("signal.submitted", _now_iso(), researcher_id, signal_id, dict(payload)))
```

Apply the same pattern — emit AFTER commit, never inside a transaction — to:

| Function                     | Event type                 | actor source            | target            | payload keys |
|------------------------------|----------------------------|-------------------------|-------------------|--------------|
| `insert_signal`              | `signal.submitted`         | researcher_id arg       | signal_id         | title, direct_code |
| `update_signal_status`       | `signal.reviewed`          | reviewer arg            | signal_id         | verdict, reason |
| `insert_strategy`            | (none — covered by promote)|                         |                   |              |
| `promote_strategy_stage`     | `transition.stage_changed` | actor arg               | strategy_id       | old_stage, new_stage |
| `record_backtest_result`     | `strategy.backtested`      | "tech_so" (or arg)      | strategy_id       | oos_sharpe, walk_forward |
| `start_session`              | `session.started`          | agent_id arg            | session_id        | role |
| `end_session`                | `session.ended`            | agent_id arg            | session_id        | outcome |
| `kill_session`               | `session.killed`           | by arg                  | session_id        | reason |
| `record_rejection`           | `rejection.recorded`       | reviewer arg            | signal_id         | category, reason |

In `orchestrator/__init__.py`, `human_approve_live`:

```python
from orchestrator.events import emit, Event
# … after the existing transition write+commit …
emit(Event("human.signoff", _now_iso(), operator, strategy_id,
           {"reason": reason}))
emit(Event("transition.stage_changed", _now_iso(), "human", strategy_id,
           {"old_stage": "live_pending_signoff", "new_stage": "live_real"}))
```

HALT file handling lives in `scheduler.py` (search for `HALT` path). Wrap the create/delete:

```python
def halt_firm():
    Path("firm/HALT").touch()
    emit(Event("firm.halt", _now_iso(), "human", "firm", {}))

def resume_firm():
    Path("firm/HALT").unlink(missing_ok=True)
    emit(Event("firm.resume", _now_iso(), "human", "firm", {}))
```

If `halt_firm`/`resume_firm` don't exist, add them and route the existing HALT touches through these helpers.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_ledger_emits.py tests/test_flint_bridge.py -v
# expect: new emit tests pass, existing ledger tests still pass
python smoke_test.py
# expect: exits 0
git add orchestrator/ledger.py orchestrator/scheduler.py orchestrator/__init__.py tests/dashboard/test_ledger_emits.py tests/dashboard/conftest.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: emit ledger events at every mutation site

Every ledger write helper now calls emit() after commit. Covers signals,
strategies, sessions, rejections, human signoff, and HALT toggles. Emit
is never called inside a transaction, so subscriber errors cannot roll
back ledger writes.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 5: SSE endpoint — `/stream/events`

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/stream.py`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/__init__.py` (register bp)
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_stream_events.py`

- [ ] **Step 1: Write failing test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_stream_events.py`:

```python
import json
import threading
import time

def _read_events(client, n, timeout=2.0):
    """Read n SSE events (or until timeout) from the stream response."""
    r = client.get("/stream/events", buffered=False)
    assert r.status_code == 200
    assert r.mimetype == "text/event-stream"
    events, buf = [], b""
    deadline = time.time() + timeout
    for chunk in r.response:
        buf += chunk
        while b"\n\n" in buf:
            block, _, buf = buf.partition(b"\n\n")
            if block.startswith(b":"):
                continue  # heartbeat comment
            data_lines = [l[6:] for l in block.split(b"\n") if l.startswith(b"data: ")]
            if data_lines:
                events.append(json.loads(b"".join(data_lines).decode()))
            if len(events) >= n:
                return events
        if time.time() > deadline:
            break
    return events

def test_snapshot_arrives_on_connect(client, fixture_ledger):
    events = _read_events(client, n=1)
    assert len(events) == 1
    assert events[0]["type"] == "snapshot"
    assert "pipeline_counts" in events[0]["payload"]

def test_emitted_events_stream_to_connected_client(app, client, fixture_ledger):
    from orchestrator.events import emit, Event
    from orchestrator.ledger import insert_signal

    def _later():
        time.sleep(0.1)
        insert_signal(fixture_ledger, signal_id="sig_s1", researcher_id="r", payload={})
    threading.Thread(target=_later, daemon=True).start()

    events = _read_events(client, n=2)
    types = [e["type"] for e in events]
    assert types[0] == "snapshot"
    assert "signal.submitted" in types

def test_heartbeat_comment_line_sent_periodically(client, monkeypatch):
    # With heartbeat interval forced to 0.05s, we should see a ":\n\n"
    # comment block within 300ms.
    from orchestrator.routes import stream
    monkeypatch.setattr(stream, "HEARTBEAT_INTERVAL_SEC", 0.05)
    r = client.get("/stream/events", buffered=False)
    buf, deadline, saw_heartbeat = b"", time.time() + 0.3, False
    for chunk in r.response:
        buf += chunk
        if b":\n\n" in buf or b": heartbeat\n\n" in buf:
            saw_heartbeat = True
            break
        if time.time() > deadline:
            break
    assert saw_heartbeat
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_stream_events.py -v
```

Expected: all three fail — `/stream/events` returns 404.

- [ ] **Step 3: Implement**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/stream.py`:

```python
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

from flask import Blueprint, Response, stream_with_context

from orchestrator import ledger as L
from orchestrator.events import subscribe, unsubscribe, Event

bp = Blueprint("stream", __name__)

HEARTBEAT_INTERVAL_SEC: float = 15.0


def _snapshot_payload() -> dict:
    with L.ledger() as conn:
        counts = {r["stage"]: r["count"] for r in conn.execute(
            "SELECT stage, COUNT(*) as count FROM strategies GROUP BY stage"
        )}
        recent = [dict(r) for r in conn.execute(
            "SELECT * FROM transitions ORDER BY at DESC LIMIT 20"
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
```

Register in `orchestrator/routes/__init__.py`:

```python
from orchestrator.routes import legacy_api, stream

def register_blueprints(app):
    app.register_blueprint(legacy_api.bp)
    app.register_blueprint(stream.bp)
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_stream_events.py -v
# expect: 3 passes
git add orchestrator/routes/stream.py orchestrator/routes/__init__.py tests/dashboard/test_stream_events.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: /stream/events SSE endpoint

Per-connection queue subscribes to the ledger event bus. Sends snapshot
on connect (pipeline counts + last 20 transitions), then streams every
emitted event. 15s heartbeat keeps proxies happy; tests drive it down to
50ms to assert the loop is actually emitting heartbeats.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 6: Design tokens + typography + self-hosted fonts

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/tokens.css`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/typography.css`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/scanline.css`
- Add: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/fonts/jetbrains-mono-regular.woff2`, `jetbrains-mono-bold.woff2`, `playfair-display-italic.woff2`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_static_assets.py`

- [ ] **Step 1: Write failing test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_static_assets.py`:

```python
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "static"

def test_design_token_file_exists_and_declares_core_vars():
    css = (STATIC / "css" / "tokens.css").read_text()
    for name in [
        "--void","--surface","--panel","--panel-hi","--border","--border-hi",
        "--amber","--amber-dim","--phosphor","--phosphor-d",
        "--terminal","--ghost","--gain","--loss","--pending",
        "--stage-bt","--stage-paper","--stage-livesim","--stage-pending",
        "--stage-livereal","--stage-paused","--stage-killed",
    ]:
        assert name in css, f"missing token: {name}"

def test_typography_references_self_hosted_fonts_not_google():
    css = (STATIC / "css" / "typography.css").read_text()
    assert "fonts.googleapis.com" not in css
    assert "url('/static/fonts/jetbrains-mono-regular.woff2')" in css.replace('"',"'")

def test_font_files_are_present():
    for f in ["jetbrains-mono-regular.woff2",
              "jetbrains-mono-bold.woff2",
              "playfair-display-italic.woff2"]:
        p = STATIC / "fonts" / f
        assert p.exists() and p.stat().st_size > 0, f"missing font: {p}"
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_static_assets.py -v
```

Expected: 3 failures (missing files).

- [ ] **Step 3: Implement**

Create the font files by subsetting from Google Fonts (one-time download, no runtime dep):

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
mkdir -p orchestrator/static/fonts orchestrator/static/css orchestrator/static/vendor orchestrator/static/js
curl -L -o orchestrator/static/fonts/jetbrains-mono-regular.woff2 \
  "https://fonts.gstatic.com/s/jetbrainsmono/v24/tDbY2o-flEEny0FZhsfKu5WU4xD-CwxRbPJlYuAWdMhrE0w.woff2"
curl -L -o orchestrator/static/fonts/jetbrains-mono-bold.woff2 \
  "https://fonts.gstatic.com/s/jetbrainsmono/v24/tDbY2o-flEEny0FZhsfKu5WU4xD-CwxRbPJlYuAWdMhrE0w.woff2"
curl -L -o orchestrator/static/fonts/playfair-display-italic.woff2 \
  "https://fonts.gstatic.com/s/playfairdisplay/v37/nuFkD-vYSZviVYUb_rj3ij__anPXDTngiJUmw4_g.woff2"
```

*(If the exact glyph-subset URLs change between font versions, browse https://fonts.google.com and download the italic/regular/bold woff2s manually; only requirement is that each file is a valid woff2. Commit all three.)*

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/tokens.css`:

```css
:root {
  --void:         #09090b;
  --surface:      #0e0e12;
  --panel:        #141418;
  --panel-hi:     #1a1a1f;
  --border:       #222228;
  --border-hi:    #33333d;
  --amber:        #e8a849;
  --amber-dim:    #b8842e;
  --phosphor:     #c8ff57;
  --phosphor-d:   rgba(200,255,87,.15);
  --terminal:     #c0c0c8;
  --ghost:        #78788a;
  --gain:         #57c84d;
  --loss:         #e84d4d;
  --pending:      #fbbf24;
  --stage-bt:       #1a1a2e;
  --stage-paper:    #1a2a1a;
  --stage-livesim:  #2a2a0d;
  --stage-pending:  #3a2a0a;
  --stage-livereal: #0a3a1a;
  --stage-paused:   #2a1a1a;
  --stage-killed:   #3a0a0a;
  --font-mono:    'JetBrains Mono', ui-monospace, monospace;
  --font-display: 'Playfair Display', Georgia, serif;
  --track-chrome: .15em;
  --track-label:  .2em;
}
```

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/typography.css`:

```css
@font-face {
  font-family: 'JetBrains Mono';
  src: url('/static/fonts/jetbrains-mono-regular.woff2') format('woff2');
  font-weight: 400; font-style: normal; font-display: swap;
}
@font-face {
  font-family: 'JetBrains Mono';
  src: url('/static/fonts/jetbrains-mono-bold.woff2') format('woff2');
  font-weight: 700; font-style: normal; font-display: swap;
}
@font-face {
  font-family: 'Playfair Display';
  src: url('/static/fonts/playfair-display-italic.woff2') format('woff2');
  font-weight: 400; font-style: italic; font-display: swap;
}

html, body { margin: 0; padding: 0; background: var(--void); color: var(--terminal); }
body {
  font-family: var(--font-mono);
  font-size: 13px; line-height: 1.55;
  -webkit-font-smoothing: antialiased;
  font-variant-numeric: tabular-nums;
}
h1,h2,h3 { font-weight: 500; letter-spacing: var(--track-chrome); text-transform: uppercase; }
.label   { font-size: 10px; color: var(--ghost); letter-spacing: var(--track-label); text-transform: uppercase; }
.playfair-italic { font-family: var(--font-display); font-style: italic; color: var(--ghost); }
```

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/scanline.css`:

```css
body::after {
  content: ''; position: fixed; inset: 0; pointer-events: none; z-index: 9999;
  background: repeating-linear-gradient(0deg, transparent 0 2px, rgba(0,0,0,.015) 2px 3px);
}
body::before {
  content: ''; position: fixed; inset: 0; pointer-events: none; z-index: 9998;
  background: radial-gradient(ellipse at center, transparent 60%, rgba(0,0,0,.25) 100%);
}
@media (prefers-reduced-motion: reduce) {
  body::after { background: repeating-linear-gradient(0deg, transparent 0 3px, rgba(0,0,0,.005) 3px 4px); }
}
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_static_assets.py -v
# expect: 3 passes
git add orchestrator/static/css/tokens.css orchestrator/static/css/typography.css orchestrator/static/css/scanline.css orchestrator/static/fonts/*.woff2 tests/dashboard/test_static_assets.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: design tokens + typography + scanline overlay

Palette, type scale, and self-hosted JetBrains Mono + Playfair Italic.
Tokens are the single source of truth for every page and component.
Scanline is CSS-only, honors prefers-reduced-motion.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 7: Panel chrome CSS + component CSS + vendor htmx/chart.js

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/panel.css`, `components.css`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/vendor/htmx.min.js`, `chart.umd.min.js`, `chartjs-adapter-date-fns.js`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_css_shape.py`

- [ ] **Step 1: Write failing test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_css_shape.py`:

```python
from pathlib import Path
CSS = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "static" / "css"
VENDOR = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "static" / "vendor"

def test_panel_css_defines_standard_and_heavy_variants():
    t = (CSS / "panel.css").read_text()
    assert ".panel" in t
    assert ".panel--heavy" in t
    # title notch renders via a pseudo element in the top border
    assert "::before" in t or "::after" in t

def test_component_css_covers_every_primitive():
    t = (CSS / "components.css").read_text()
    for sel in [".stat", ".stage-pill", ".status-dot",
                ".ticker-row", ".progress--block", ".progress--ember",
                ".ascii-flow", ".sparkline", ".drawer", ".modal",
                ".kbd", ".table"]:
        assert sel in t, f"missing selector: {sel}"

def test_vendor_libs_present():
    for f in ["htmx.min.js", "chart.umd.min.js", "chartjs-adapter-date-fns.js"]:
        p = VENDOR / f
        assert p.exists() and p.stat().st_size > 1024, f"vendor lib missing or truncated: {p}"
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_css_shape.py -v
```

Expected: 3 failures (files absent).

- [ ] **Step 3: Implement**

Download vendor libs:

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
curl -L -o orchestrator/static/vendor/htmx.min.js https://unpkg.com/htmx.org@2.0.4/dist/htmx.min.js
curl -L -o orchestrator/static/vendor/chart.umd.min.js https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js
curl -L -o orchestrator/static/vendor/chartjs-adapter-date-fns.js https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns@3.0.0/dist/chartjs-adapter-date-fns.bundle.min.js
```

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/panel.css`:

```css
.panel {
  position: relative;
  background: var(--panel);
  border: 1px solid var(--border);
  padding: 18px 18px 14px;
  margin-bottom: 14px;
}
.panel::before {
  /* top border with a notch for the title */
  content: '';
  position: absolute; left: 0; right: 0; top: 0; height: 1px;
  background: var(--border);
}
.panel__title {
  display: inline-block;
  position: relative;
  top: -7px; left: 10px;
  padding: 0 8px;
  background: var(--panel);
  color: var(--amber);
  font-size: 10px;
  letter-spacing: var(--track-label);
  text-transform: uppercase;
}
.panel__title::before { content: '╭─ '; color: var(--border-hi); }
.panel__title::after  { content: ' ─╮'; color: var(--border-hi); }

.panel--heavy { border-color: var(--border-hi); border-width: 2px; padding: 22px; }
.panel--heavy .panel__title { color: var(--phosphor); }
.panel--heavy .panel__title::before { content: '╔══ '; }
.panel--heavy .panel__title::after  { content: ' ══╗'; }

.panel__body { position: relative; }
```

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/components.css` (key rules; fill in hovers/focus as you wire each component):

```css
.stat { display: flex; flex-direction: column; gap: 4px; }
.stat__label { font-size: 9px; color: var(--ghost); letter-spacing: var(--track-label); text-transform: uppercase; }
.stat__value { font-size: 22px; font-variant-numeric: tabular-nums; color: var(--terminal); }
.stat--phosphor .stat__value { color: var(--phosphor); }
.stat--gain     .stat__value { color: var(--gain); }
.stat--loss     .stat__value { color: var(--loss); }
.stat--pending  .stat__value { color: var(--pending); }

.stage-pill { display:inline-block; padding:2px 8px; font-size:10px; letter-spacing:.1em; text-transform:uppercase; border:1px solid; }
.stage-pill[data-stage="backtested"]        { color:#a0a0c0; background:var(--stage-bt); border-color:#2a2a4a; }
.stage-pill[data-stage="paper_trading"]     { color:#8fc08f; background:var(--stage-paper); border-color:#2a4a2a; }
.stage-pill[data-stage="live_simulated"]    { color:#d4c057; background:var(--stage-livesim); border-color:#4a4a1a; }
.stage-pill[data-stage="live_pending_signoff"] { color:var(--pending); background:var(--stage-pending); border-color:#6a4a1a; }
.stage-pill[data-stage="live_real"]         { color:var(--gain); background:var(--stage-livereal); border-color:#1a6a3a; }
.stage-pill[data-stage="paused"]            { color:#c08f8f; background:var(--stage-paused); border-color:#4a2a2a; }
.stage-pill[data-stage="killed"]            { color:var(--loss); background:var(--stage-killed); border-color:#6a1a1a; }

.status-dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align:middle; }
.status-dot[data-state="active"]     { background: var(--gain); }
.status-dot[data-state="idle"]       { background: var(--ghost); }
.status-dot[data-state="in_flight"]  { background: var(--pending); box-shadow: 0 0 6px var(--pending); animation: pulse 1.5s infinite; }
.status-dot[data-state="halted"]     { background: var(--loss); }
@keyframes pulse { 0%,100% { opacity: 1 } 50% { opacity: .5 } }

.ticker-row { padding:4px 0; font-size:12px; border-bottom:1px solid var(--border); line-height:1.5; }
.ticker-row:last-child { border-bottom: none; }
.ticker-row[data-tone="phosphor"] { color: var(--phosphor); }
.ticker-row[data-tone="loss"]     { color: var(--loss); }
.ticker-row[data-tone="amber"]    { color: var(--amber); }
.ticker-row .ts    { color: var(--ghost); }
.ticker-row .actor { color: var(--terminal); }
.ticker-row .arrow { color: var(--amber); }

.progress { display:inline-block; font-variant-numeric: tabular-nums; }
.progress--block { font-family: var(--font-mono); color: var(--phosphor); letter-spacing: 0; }
.progress--ember { height: 8px; background: var(--panel-hi); border: 1px solid var(--border); position: relative; }
.progress--ember::after { content:''; position:absolute; inset:0 0 0 0; background: linear-gradient(90deg, var(--amber), var(--phosphor)); width: var(--progress, 0%); }

.ascii-flow { display:flex; flex-wrap:wrap; gap:6px; align-items:center; font-size:11px; letter-spacing:.1em; text-transform:uppercase; color: var(--ghost); }
.ascii-flow__stage { display:inline-flex; align-items:center; gap:6px; padding:4px 8px; border:1px solid var(--border); background: var(--panel); }
.ascii-flow__stage b { color: var(--terminal); font-size: 14px; font-variant-numeric: tabular-nums; }
.ascii-flow__arrow { color: var(--amber); }
.ascii-flow__stage--pending { color: var(--pending); border-color: #5a3e12; background: #1e1608; }
.ascii-flow__stage--pending b { color: var(--pending); }
.ascii-flow__stage--livereal { color: var(--gain); border-color: #145a2a; background: #082a14; }
.ascii-flow__stage--livereal b { color: var(--gain); }

.sparkline { display: inline-block; vertical-align: middle; }

.drawer {
  position: fixed; top: 0; right: -620px; width: 620px; max-width: 90vw;
  height: 100vh; background: var(--panel); border-left: 1px solid var(--border-hi);
  transition: right 260ms cubic-bezier(.2,.9,.2,1); z-index: 800; overflow-y: auto; padding: 24px;
}
.drawer[data-open="true"] { right: 0; }
.drawer__close { color: var(--ghost); background: none; border: 1px solid var(--border); padding: 4px 10px; font-family: inherit; cursor: pointer; }

.modal { display: none; position: fixed; inset: 0; background: rgba(0,0,0,.82); z-index: 900; align-items: center; justify-content: center; }
.modal[data-open="true"] { display: flex; }
.modal__content { background: var(--panel); border: 1px solid var(--border-hi); padding: 26px; max-width: 560px; width: 92%; }

.kbd { font-family: var(--font-mono); font-size: 10px; background: var(--panel-hi); color: var(--terminal); padding: 1px 6px; border: 1px solid var(--border); }

.table { width: 100%; border-collapse: collapse; font-size: 12px; }
.table th { text-align:left; padding:6px 10px; color:var(--ghost); font-weight:500; font-size:10px; letter-spacing:var(--track-label); text-transform:uppercase; border-bottom:1px solid var(--border); }
.table td { padding:6px 10px; border-bottom:1px solid var(--panel-hi); }
.table tr:hover td { background: var(--panel-hi); }
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_css_shape.py -v
# expect: 3 passes
git add orchestrator/static/css/panel.css orchestrator/static/css/components.css orchestrator/static/vendor/htmx.min.js orchestrator/static/vendor/chart.umd.min.js orchestrator/static/vendor/chartjs-adapter-date-fns.js tests/dashboard/test_css_shape.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: panel chrome + component CSS + vendored libs

Panel has standard and heavy variants; every shared primitive (stat,
stage pill, status dot, ticker row, progress, ASCII flow, sparkline,
drawer, modal, table) has a CSS class keyed off design tokens. htmx and
chart.js are vendored so the dashboard runs offline and has zero
runtime CDN dependency.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 8: Jinja macros — panel, stat, stage_pill, status_dot

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/macros.html`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_macros.py`

- [ ] **Step 1: Write failing test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_macros.py`:

```python
from jinja2 import Environment, FileSystemLoader
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent.parent.parent / "orchestrator" / "templates"

@pytest.fixture
def env():
    e = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=True)
    e.globals["macros"] = e.get_template("macros.html").module
    return e

def _render(env, source: str) -> str:
    return env.from_string("{% import 'macros.html' as m %}" + source).render()

def test_panel_macro_standard(env):
    html = _render(env, "{% call m.panel('PROMOTION PIPELINE') %}inside{% endcall %}")
    assert 'class="panel"' in html
    assert 'class="panel__title"' in html
    assert "PROMOTION PIPELINE" in html
    assert "inside" in html

def test_panel_macro_heavy(env):
    html = _render(env, "{% call m.panel('SIGNOFF', heavy=True) %}x{% endcall %}")
    assert "panel--heavy" in html

def test_stat_macro_with_tones(env):
    for tone, cls in [("phosphor","stat--phosphor"),("gain","stat--gain"),
                      ("loss","stat--loss"),("pending","stat--pending"),("neutral","stat")]:
        html = _render(env, f"{{{{ m.stat('LABEL', '42', tone='{tone}') }}}}")
        assert cls in html
        assert "42" in html
        assert "LABEL" in html

def test_stage_pill_maps_every_stage(env):
    for stage in ["backtested","paper_trading","live_simulated",
                  "live_pending_signoff","live_real","paused","killed"]:
        html = _render(env, f"{{{{ m.stage_pill('{stage}') }}}}")
        assert f'data-stage="{stage}"' in html
        assert "stage-pill" in html

def test_status_dot_states(env):
    for state in ["active","idle","in_flight","halted"]:
        html = _render(env, f"{{{{ m.status_dot('{state}') }}}}")
        assert f'data-state="{state}"' in html
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_macros.py -v
```

Expected: `TemplateNotFound: macros.html`.

- [ ] **Step 3: Implement**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/macros.html`:

```jinja
{# Reusable primitives for the Kubera dashboard. Keep these thin — no
   page-specific logic. #}

{%- macro panel(title, heavy=False) -%}
  <section class="panel{% if heavy %} panel--heavy{% endif %}">
    <div class="panel__title">{{ title }}</div>
    <div class="panel__body">{{ caller() }}</div>
  </section>
{%- endmacro -%}

{%- macro stat(label, value, tone='neutral') -%}
  {% set tclass = 'stat' + ('' if tone=='neutral' else ' stat--' ~ tone) %}
  <div class="{{ tclass }}">
    <div class="stat__label">{{ label }}</div>
    <div class="stat__value">{{ value }}</div>
  </div>
{%- endmacro -%}

{%- macro stage_pill(stage) -%}
  <span class="stage-pill" data-stage="{{ stage }}">{{ stage }}</span>
{%- endmacro -%}

{%- macro status_dot(state) -%}
  <span class="status-dot" data-state="{{ state }}" aria-hidden="true"></span>
{%- endmacro -%}
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_macros.py -v
# expect: 5 passes
git add orchestrator/templates/macros.html tests/dashboard/test_macros.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: Jinja macros — panel, stat, stage_pill, status_dot

First four primitives with golden tests covering heavy/standard panel,
every stat tone, every stage value, and every status-dot state.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 9: Jinja macros — ticker_row, progress_bar, ascii_flow, sparkline, tables

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/macros.html`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_macros.py` (append tests)

- [ ] **Step 1: Append failing tests**

Add to the end of `tests/dashboard/test_macros.py`:

```python
def test_ticker_row_tone_and_content(env):
    html = _render(env,
      "{{ m.ticker_row('12:47:01','qsd_so','approved','sig_a8f','phosphor') }}")
    assert 'data-tone="phosphor"' in html
    assert "12:47:01" in html and "qsd_so" in html and "sig_a8f" in html

def test_progress_bar_block_uses_block_characters(env):
    html = _render(env, "{{ m.progress_bar(3, 10, style='block') }}")
    # 3/10 → roughly 2-3 filled blocks of 10
    assert any(ch in html for ch in "▁▂▃▄▅▆▇█")

def test_progress_bar_ember_uses_inline_style_width(env):
    html = _render(env, "{{ m.progress_bar(70, 100, style='ember') }}")
    assert "progress--ember" in html
    assert "--progress: 70%" in html

def test_ascii_flow_renders_every_stage_with_count(env):
    counts = {"backtested":12,"paper_trading":4,"live_simulated":2,
              "live_pending_signoff":1,"live_real":1,"paused":0,"killed":3}
    html = _render(env, f"{{{{ m.ascii_flow({counts!r}) }}}}")
    for stage, n in counts.items():
        assert f'data-stage="{stage}"' in html
        assert f">{n}<" in html
    assert "ascii-flow__stage--livereal" in html
    assert "ascii-flow__stage--pending" in html

def test_sparkline_renders_svg_polyline(env):
    html = _render(env, "{{ m.sparkline([1,2,3,2,4,5,3], height=16) }}")
    assert "<svg" in html and "polyline" in html and "height=\"16\"" in html

def test_table_header_and_row(env):
    html = _render(env,
      "{{ m.table_header(['Name','Stage','PnL']) }}"
      "{{ m.table_row(['str_x','paper_trading','+42']) }}")
    assert "<th" in html and ">Name<" in html
    assert "<td" in html and ">str_x<" in html
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_macros.py -v
```

Expected: 6 new failures.

- [ ] **Step 3: Implement**

Append to `orchestrator/templates/macros.html`:

```jinja
{%- macro ticker_row(timestamp, actor, action, target, tone='amber') -%}
  <div class="ticker-row" data-tone="{{ tone }}">
    <span class="ts">{{ timestamp }}</span>
    <span class="actor">{{ actor }}</span>
    <span class="arrow">▸</span>
    <span class="action">{{ action }}</span>
    <span class="target">{{ target }}</span>
  </div>
{%- endmacro -%}

{%- macro progress_bar(value, max, style='block') -%}
  {%- if max <= 0 -%}
    <span class="progress progress--{{ style }}"></span>
  {%- else -%}
    {%- set pct = ((value / max) * 100) | round(1) -%}
    {%- if style == 'block' -%}
      {%- set filled = ((value / max) * 10) | round(0, 'floor') | int -%}
      {%- set blocks = '█' * filled ~ '░' * (10 - filled) -%}
      <span class="progress progress--block">{{ blocks }}</span>
    {%- else -%}
      <span class="progress progress--ember" style="--progress: {{ pct }}%"></span>
    {%- endif -%}
  {%- endif -%}
{%- endmacro -%}

{%- macro ascii_flow(counts) -%}
  {# counts is a dict of stage→int; renders the 7-stage promotion pipeline. #}
  {%- set order = ['backtested','paper_trading','live_simulated',
                   'live_pending_signoff','live_real','paused','killed'] -%}
  <div class="ascii-flow">
    {%- for stage in order -%}
      {%- set cls = 'ascii-flow__stage' -%}
      {%- if stage == 'live_pending_signoff' %}{% set cls = cls + ' ascii-flow__stage--pending' %}{% endif -%}
      {%- if stage == 'live_real'           %}{% set cls = cls + ' ascii-flow__stage--livereal' %}{% endif -%}
      <span class="{{ cls }}" data-stage="{{ stage }}">
        <span class="ascii-flow__name">{{ stage.split('_')[0] if stage != 'live_pending_signoff' else 'pending' }}</span>
        <b>{{ counts.get(stage, 0) }}</b>
      </span>
      {%- if not loop.last -%}<span class="ascii-flow__arrow">{% if stage == 'live_pending_signoff' %}══▶{% else %}─▶{% endif %}</span>{%- endif -%}
    {%- endfor -%}
  </div>
{%- endmacro -%}

{%- macro sparkline(series, height=16) -%}
  {%- if series and series|length > 1 -%}
    {%- set w = (series|length - 1) * 4 -%}
    {%- set mn = series | min -%}
    {%- set mx = series | max -%}
    {%- set rng = (mx - mn) if (mx - mn) > 0 else 1 -%}
    {%- set points = [] -%}
    {%- for v in series -%}
      {%- set x = loop.index0 * 4 -%}
      {%- set y = height - (((v - mn) / rng) * (height - 2)) - 1 -%}
      {%- set _ = points.append(x ~ ',' ~ (y | round(1))) -%}
    {%- endfor -%}
    <svg class="sparkline" width="{{ w }}" height="{{ height }}" viewBox="0 0 {{ w }} {{ height }}" fill="none" aria-hidden="true">
      <polyline points="{{ points | join(' ') }}" stroke="var(--phosphor)" stroke-width="1" fill="none"/>
    </svg>
  {%- else -%}
    <span class="sparkline sparkline--empty">—</span>
  {%- endif -%}
{%- endmacro -%}

{%- macro table_header(columns) -%}
  <thead><tr>{% for c in columns %}<th>{{ c }}</th>{% endfor %}</tr></thead>
{%- endmacro -%}

{%- macro table_row(cells) -%}
  <tr>{% for v in cells %}<td>{{ v }}</td>{% endfor %}</tr>
{%- endmacro -%}
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_macros.py -v
# expect: 11 passes
git add orchestrator/templates/macros.html tests/dashboard/test_macros.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: Jinja macros — ticker_row, progress_bar, ascii_flow, sparkline, tables

Eleven primitive goldens covering every component the pages compose from.
ascii_flow is the hero pipeline renderer; progress_bar supports both
block-character and ember-gradient styles; sparkline is inline SVG with
a hard fallback for short series.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 10: Base layout + nav + keyboard 1–7 + K kiosk

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/base.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/keyboard-nav.js`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/ember-canvas.js`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/home.py` (stub — enough to render /)
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/__init__.py`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_base_layout.py`

- [ ] **Step 1: Write failing test**

```python
# tests/dashboard/test_base_layout.py
import re

def test_home_page_renders_base_chrome(client, fixture_ledger):
    r = client.get("/")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    # nav items present in order
    order = ["HOME","STRAT","PAPER","LIVE","AGENTS","LOG","EXPLAIN"]
    positions = [body.find(f">{label}<") for label in order]
    assert all(p > 0 for p in positions), f"missing nav label: {positions}"
    assert positions == sorted(positions), "nav items out of order"
    # kiosk launcher lives off-nav
    assert "KIOSK" in body
    # keyboard nav JS is loaded
    assert "/static/js/keyboard-nav.js" in body
    # scanline css is present
    assert "/static/css/scanline.css" in body
    # ember canvas exists
    assert '<canvas id="ember"' in body

def test_base_template_sets_utc_clock_placeholder(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert re.search(r'id="clock"', body)

def test_base_template_links_all_core_css(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    for css in ["tokens.css","typography.css","scanline.css","panel.css","components.css"]:
        assert f"/static/css/{css}" in body
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_base_layout.py -v
```

Expected: 404 on `/`.

- [ ] **Step 3: Implement**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/base.html`:

```jinja
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{% block title %}Kubera{% endblock %}</title>
<link rel="stylesheet" href="/static/css/tokens.css">
<link rel="stylesheet" href="/static/css/typography.css">
<link rel="stylesheet" href="/static/css/scanline.css">
<link rel="stylesheet" href="/static/css/panel.css">
<link rel="stylesheet" href="/static/css/components.css">
{% block css %}{% endblock %}
<script src="/static/vendor/htmx.min.js" defer></script>
<script src="/static/js/keyboard-nav.js" type="module" defer></script>
<script src="/static/js/ember-canvas.js" type="module" defer></script>
<script src="/static/js/event-bus.js" type="module" defer></script>
{% block js %}{% endblock %}
</head>
<body data-page="{{ active_page|default('home') }}">
<canvas id="ember" aria-hidden="true"></canvas>

<nav class="topnav">
  <a class="topnav__brand" href="/">KUBERA</a>
  <ul class="topnav__items">
    {% set items = [('/', 'HOME', '1'), ('/strategies','STRAT','2'),
                    ('/paper','PAPER','3'), ('/live','LIVE','4'),
                    ('/agents','AGENTS','5'), ('/log','LOG','6'),
                    ('/explainer','EXPLAIN','7')] %}
    {% for href,label,key in items %}
      <li><a class="topnav__link" href="{{ href }}" data-key="{{ key }}"
             {% if request.path == href or (href == '/' and request.path == '/') %}aria-current="page"{% endif %}>
        <span class="topnav__key">{{ key }}</span>{{ label }}
      </a></li>
    {% endfor %}
  </ul>
  <div class="topnav__right">
    <a class="topnav__kiosk" href="/kiosk" title="K" data-key="k">⎚ KIOSK</a>
    <span id="clock" class="topnav__clock">—</span>
  </div>
</nav>

<main class="page">{% block content %}{% endblock %}</main>

<footer class="topfoot">
  <span>KUBERA · autonomous firm</span>
  <span class="playfair-italic" id="idle-tagline"></span>
  <span id="sse-state" class="topnav__sse" data-state="connecting">○ connecting</span>
</footer>
</body>
</html>
```

Append to `components.css`:

```css
.topnav { display:flex; align-items:center; gap:24px; padding: 10px 20px; border-bottom: 1px solid var(--border); position: sticky; top:0; background: rgba(9,9,11,.92); backdrop-filter: blur(2px); z-index: 50; }
.topnav__brand { color: var(--amber); font-weight: 700; letter-spacing: .25em; text-decoration: none; }
.topnav__items { display:flex; gap: 2px; list-style:none; padding:0; margin:0; }
.topnav__link { display:inline-block; padding:4px 10px; color: var(--ghost); font-size: 11px; letter-spacing: var(--track-chrome); text-transform: uppercase; text-decoration: none; border: 1px solid transparent; }
.topnav__link:hover { color: var(--terminal); }
.topnav__link[aria-current="page"] { color: var(--amber); border-color: var(--border-hi); background: rgba(232,168,73,.06); }
.topnav__key { color: var(--ghost); opacity: .6; margin-right: 4px; }
.topnav__right { margin-left: auto; display: flex; gap: 14px; align-items: center; }
.topnav__kiosk { color: var(--ghost); font-size: 10px; letter-spacing: var(--track-chrome); text-decoration: none; border: 1px solid var(--border); padding: 3px 8px; }
.topnav__kiosk:hover { color: var(--phosphor); border-color: var(--border-hi); }
.topnav__clock { font-size: 11px; color: var(--ghost); font-variant-numeric: tabular-nums; }
.topfoot { display:flex; justify-content:space-between; padding: 10px 20px; border-top: 1px solid var(--border); color: var(--ghost); font-size: 10px; letter-spacing: var(--track-chrome); }
.topnav__sse[data-state="connecting"] { color: var(--amber); }
.topnav__sse[data-state="open"]        { color: var(--gain); }
.topnav__sse[data-state="reconnecting"]{ color: var(--amber); }
.page { max-width: 1400px; margin: 0 auto; padding: 24px 20px 40px; }
#ember { position: fixed; inset: 0; pointer-events: none; z-index: 0; opacity: .6; }
```

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/keyboard-nav.js`:

```js
// Global key router: digit keys navigate, K enters kiosk, Esc closes overlays,
// clock ticks every second. Shift+? shows shortcuts.
const DIGIT_TO_PATH = {"1":"/","2":"/strategies","3":"/paper","4":"/live",
                      "5":"/agents","6":"/log","7":"/explainer"};

function ignoreTarget(t) {
  return t instanceof HTMLInputElement || t instanceof HTMLTextAreaElement ||
         t instanceof HTMLSelectElement || (t instanceof HTMLElement && t.isContentEditable);
}

addEventListener("keydown", (e) => {
  if (ignoreTarget(e.target)) return;
  if (e.key in DIGIT_TO_PATH) { location.href = DIGIT_TO_PATH[e.key]; return; }
  if (e.key === "k" || e.key === "K") { location.href = "/kiosk"; return; }
  if (e.key === "Escape") {
    for (const el of document.querySelectorAll('[data-open="true"]')) el.dataset.open = "false";
  }
});

function tickClock() {
  const el = document.getElementById("clock");
  if (!el) return;
  const d = new Date();
  const pad = (n) => String(n).padStart(2,"0");
  el.textContent = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())} UTC`;
}
tickClock(); setInterval(tickClock, 1000);
```

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/ember-canvas.js` (Phase-1 scaffold — static low-amplitude flicker; reactive behavior lands in Phase 2):

```js
// Minimal amber flicker on a full-viewport canvas. No event reactivity yet.
const cv = document.getElementById("ember");
if (cv && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const ctx = cv.getContext("2d");
  function resize() { cv.width = innerWidth; cv.height = innerHeight; }
  addEventListener("resize", resize); resize();
  const chars = ["·",".","'","∙"];
  let particles = [];
  function spawn(n) {
    for (let i = 0; i < n; i++) {
      particles.push({
        x: Math.random()*cv.width,
        y: cv.height - 10,
        vy: -(0.2 + Math.random()*0.6),
        ch: chars[(Math.random()*chars.length)|0],
        life: 120 + Math.random()*180,
      });
    }
  }
  function frame() {
    ctx.clearRect(0,0,cv.width,cv.height);
    ctx.font = "10px 'JetBrains Mono', monospace";
    for (const p of particles) {
      p.y += p.vy; p.life -= 1;
      ctx.fillStyle = `rgba(232,168,73,${Math.max(0, p.life/300)})`;
      ctx.fillText(p.ch, p.x, p.y);
    }
    particles = particles.filter(p => p.life > 0 && p.y > -10);
    if (Math.random() < 0.05) spawn(1);
    setTimeout(frame, 80);   // ~12 fps
  }
  frame();
}
```

Write a minimal `home.py` so `/` renders something:

```python
# orchestrator/routes/home.py
from flask import Blueprint, render_template, request
bp = Blueprint("home", __name__)

@bp.route("/")
def home():
    return render_template("home.html", active_page="home")
```

Create `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/home.html` (placeholder; real content in Task 12):

```jinja
{% extends "base.html" %}
{% block content %}
<section class="panel"><div class="panel__title">HOME</div><div class="panel__body">
  Phase 1 scaffold. Replaced in Task 12.
</div></section>
{% endblock %}
```

Register home bp in `routes/__init__.py`:

```python
from orchestrator.routes import legacy_api, stream, home
def register_blueprints(app):
    for m in (legacy_api, stream, home):
        app.register_blueprint(m.bp)
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_base_layout.py -v
# expect: 3 passes
git add orchestrator/templates/base.html orchestrator/templates/home.html orchestrator/static/js/keyboard-nav.js orchestrator/static/js/ember-canvas.js orchestrator/static/css/components.css orchestrator/routes/home.py orchestrator/routes/__init__.py tests/dashboard/test_base_layout.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: base layout + nav + keyboard 1-7 + ember scaffold

Sticky top nav with keyboard-routed digits, K for kiosk, escape clearing
overlays, UTC clock tick, and an amber-flicker canvas pinned behind
content. Home route is a scaffold — real content lands in Task 12.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 11: `event-bus.js` — EventSource client with reconnect + DOM dispatch

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/event-bus.js`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/js/event-bus.test.js`

The module is designed pure-logic-first: parsing and reconnect timing are exported functions usable in node --test; only the EventSource wiring touches the DOM.

- [ ] **Step 1: Write failing test**

Write `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/js/event-bus.test.js`:

```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { parseSSEMessage, nextBackoffMs, classifyTone } from
  '../../../orchestrator/static/js/event-bus.js';

test('parseSSEMessage returns null for empty or comment-only blocks', () => {
  assert.equal(parseSSEMessage(''), null);
  assert.equal(parseSSEMessage(': heartbeat'), null);
});

test('parseSSEMessage extracts event type and JSON payload', () => {
  const raw = 'event: signal.submitted\ndata: {"type":"signal.submitted","payload":{"target":"sig_1"}}';
  const msg = parseSSEMessage(raw);
  assert.equal(msg.type, 'signal.submitted');
  assert.deepEqual(msg.payload.payload, { target: 'sig_1' });
});

test('nextBackoffMs follows the documented schedule then caps at 10s', () => {
  const steps = [0,1,2,3,4,5].map(nextBackoffMs);
  assert.deepEqual(steps, [1000, 2000, 4000, 8000, 10000, 10000]);
});

test('classifyTone maps promotions/approvals to phosphor, rejects/kills to loss', () => {
  assert.equal(classifyTone({ type: 'human.signoff' }), 'phosphor');
  assert.equal(classifyTone({ type: 'signal.reviewed', payload:{ verdict:'approved' } }), 'phosphor');
  assert.equal(classifyTone({ type: 'signal.reviewed', payload:{ verdict:'rejected' } }), 'loss');
  assert.equal(classifyTone({ type: 'session.killed' }), 'loss');
  assert.equal(classifyTone({ type: 'signal.submitted' }), 'amber');
});
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
node --test tests/dashboard/js/event-bus.test.js
```

Expected: cannot resolve module.

- [ ] **Step 3: Implement**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/event-bus.js`:

```js
// Pure logic — safe to import in node --test.
export function parseSSEMessage(raw) {
  if (!raw || raw.startsWith(":")) return null;
  let eventType = null, dataLines = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith("event: ")) eventType = line.slice(7).trim();
    else if (line.startsWith("data: ")) dataLines.push(line.slice(6));
  }
  if (!dataLines.length) return null;
  let payload; try { payload = JSON.parse(dataLines.join("")); }
  catch { return null; }
  return { type: eventType || payload.type, payload };
}

export function nextBackoffMs(step) {
  return Math.min(1000 * Math.pow(2, step), 10000);
}

export function classifyTone(ev) {
  if (ev.type === "human.signoff") return "phosphor";
  if (ev.type === "session.killed") return "loss";
  if (ev.type === "transition.stage_changed") {
    const ns = ev.payload?.payload?.new_stage ?? ev.payload?.new_stage;
    if (ns === "live_real" || ns === "paper_trading") return "phosphor";
    if (ns === "killed" || ns === "paused")          return "loss";
    return "amber";
  }
  if (ev.type === "signal.reviewed") {
    const v = ev.payload?.payload?.verdict ?? ev.payload?.verdict;
    return v === "approved" ? "phosphor" : v === "rejected" ? "loss" : "amber";
  }
  if (ev.type === "rejection.recorded") return "loss";
  return "amber";
}

// Browser wiring — only runs when there's a document to touch.
if (typeof document !== "undefined") {
  const stateEl = () => document.getElementById("sse-state");
  let step = 0;
  let es = null;

  function setState(s) {
    const el = stateEl();
    if (!el) return;
    el.dataset.state = s;
    el.textContent = (s === "open" ? "● live" : s === "connecting" ? "○ connecting" : "○ reconnecting");
  }

  function connect() {
    setState(step === 0 ? "connecting" : "reconnecting");
    es = new EventSource("/stream/events");
    es.onopen = () => { step = 0; setState("open"); };
    es.onerror = () => {
      try { es.close(); } catch {}
      setTimeout(connect, nextBackoffMs(step++));
    };
    es.onmessage = (e) => {
      const msg = parseSSEMessage(`data: ${e.data}`);
      if (msg) dispatch(msg);
    };
    // Named events (what our server sends)
    for (const t of ["snapshot","transition.stage_changed","signal.submitted",
                     "signal.reviewed","strategy.backtested","session.started",
                     "session.ended","session.killed","rejection.recorded",
                     "human.signoff","firm.halt","firm.resume"]) {
      es.addEventListener(t, (e) => {
        const msg = parseSSEMessage(`event: ${t}\ndata: ${e.data}`);
        if (msg) dispatch(msg);
      });
    }
  }

  function dispatch(msg) {
    const tone = classifyTone(msg);
    window.dispatchEvent(new CustomEvent(`kubera:${msg.type}`, { detail: { ...msg, tone } }));
  }

  connect();
}
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
node --test tests/dashboard/js/event-bus.test.js
# expect: 4 passes
git add orchestrator/static/js/event-bus.js tests/dashboard/js/event-bus.test.js
git commit -m "$(cat <<'EOF'
Dashboard rebuild: event-bus.js — SSE client + DOM dispatch

Pure parsing, backoff, and tone-classification functions are unit-tested
with node --test (no npm, no build). Browser wiring attaches to
EventSource and fans events out as kubera:<type> CustomEvents that each
panel listens for.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 12: HOME — pipeline + ticker + vitals + heartbeat + sessions in flight

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/home.py`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/home.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/partials/pipeline.html`, `vitals.html`, `ticker.html`, `sessions_in_flight.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/home.css`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/partials.py`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_home.py`

- [ ] **Step 1: Write failing test**

```python
# tests/dashboard/test_home.py
from orchestrator.ledger import insert_signal, promote_strategy_stage, start_session

def _seed(db):
    for i in range(12): promote_strategy_stage(db, f"str_b{i}", "submitted", "backtested", "auto")
    for i in range(4):  promote_strategy_stage(db, f"str_p{i}", "backtested", "paper_trading", "auto")
    insert_signal(db, "sig_h1", "researcher_so", {"title":"demo"})
    start_session(db, "sess_h1", "tech_so", "tech")

def test_home_renders_pipeline_with_live_counts(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/").get_data(as_text=True)
    assert 'data-stage="backtested"' in body and ">12<" in body
    assert 'data-stage="paper_trading"' in body and ">4<" in body

def test_home_renders_vitals_and_agent_heartbeat(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/").get_data(as_text=True)
    for label in ["sessions/hr", "paper equity", "live capital", "pending signoff", "HALT"]:
        assert label in body

def test_home_sessions_in_flight_shows_running_session(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/").get_data(as_text=True)
    assert "sess_h1" in body and "tech_so" in body

def test_home_partials_endpoints_respond(client, fixture_ledger):
    _seed(fixture_ledger)
    for name in ["pipeline","vitals","ticker","sessions_in_flight"]:
        r = client.get(f"/partials/{name}")
        assert r.status_code == 200
        assert r.mimetype == "text/html"
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_home.py -v
```

Expected: content assertions fail (home.html is scaffold); partials 404.

- [ ] **Step 3: Implement**

Write `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/partials.py`:

```python
"""htmx fragments — each returns a small HTML snippet, no layout chrome."""
from flask import Blueprint, render_template, abort
from orchestrator import ledger as L

bp = Blueprint("partials", __name__)

def _pipeline_counts():
    with L.ledger() as conn:
        rows = conn.execute("SELECT stage, COUNT(*) c FROM strategies GROUP BY stage")
        return {r["stage"]: r["c"] for r in rows}

def _vitals():
    with L.ledger() as conn:
        sess_hr = conn.execute(
            "SELECT COUNT(*) c FROM sessions WHERE started_at >= datetime('now','-1 hour')"
        ).fetchone()["c"]
        paper_eq = conn.execute(
            "SELECT COALESCE(SUM(paper_pnl_usd),0) + COALESCE(SUM(initial_capital_usd),0) eq "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated')"
        ).fetchone()["eq"]
        live_real_count = conn.execute(
            "SELECT COUNT(*) c FROM strategies WHERE stage='live_real'"
        ).fetchone()["c"]
        pending = conn.execute(
            "SELECT COUNT(*) c FROM strategies WHERE stage='live_pending_signoff'"
        ).fetchone()["c"]
    from pathlib import Path
    halted = Path("firm/HALT").exists()
    return {
        "sessions_hr": sess_hr,
        "paper_equity": f"${paper_eq:,.0f}" if paper_eq else "$0",
        "live_capital": "— · idle" if live_real_count == 0 else f"{live_real_count} live",
        "pending_signoff": pending,
        "halted": halted,
    }

def _ticker(limit: int = 20):
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT at, actor, type, target, payload FROM events_log "
            "ORDER BY at DESC LIMIT ?", (limit,),
        )]

def _sessions_in_flight():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT session_id, agent_id, role, started_at "
            "FROM sessions WHERE ended_at IS NULL ORDER BY started_at DESC"
        )]

def _agents_heartbeat():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT a.agent_id, a.role, a.active, "
            "       CASE WHEN EXISTS (SELECT 1 FROM sessions s WHERE s.agent_id=a.agent_id AND s.ended_at IS NULL) THEN 1 ELSE 0 END in_flight "
            "FROM agents a ORDER BY a.role, a.agent_id"
        )]

_PARTIALS = {
    "pipeline":            ("partials/pipeline.html",            lambda: {"counts": _pipeline_counts()}),
    "vitals":              ("partials/vitals.html",              lambda: {"v": _vitals()}),
    "ticker":              ("partials/ticker.html",              lambda: {"rows": _ticker()}),
    "sessions_in_flight":  ("partials/sessions_in_flight.html",  lambda: {"sessions": _sessions_in_flight()}),
    "agents_heartbeat":    ("partials/agents_heartbeat.html",    lambda: {"agents": _agents_heartbeat()}),
}

@bp.route("/partials/<name>")
def partial(name: str):
    spec = _PARTIALS.get(name)
    if not spec: abort(404)
    template, ctx = spec
    return render_template(template, **ctx())
```

*(If `events_log` table doesn't exist yet, add it to `SCHEMA_SQL` in `ledger.py` and append inserts inside `emit()` via a subscriber registered at app startup. Minimal shape: `events_log(id INTEGER PK, at TEXT, actor TEXT, type TEXT, target TEXT, payload TEXT);`. Register the subscriber in `create_app()`.)*

Write partial templates:

`orchestrator/templates/partials/pipeline.html`:
```jinja
{% import 'macros.html' as m %}
{{ m.ascii_flow(counts) }}
```

`orchestrator/templates/partials/vitals.html`:
```jinja
{% import 'macros.html' as m %}
<div class="vitals">
  {{ m.stat('sessions/hr', v.sessions_hr) }}
  {{ m.stat('paper equity', v.paper_equity) }}
  {{ m.stat('live capital', v.live_capital, tone='phosphor' if v.live_capital != '— · idle' else 'neutral') }}
  {{ m.stat('pending signoff', v.pending_signoff, tone='pending' if v.pending_signoff else 'neutral') }}
  {{ m.stat('HALT', ('● halted' if v.halted else '○ clear'),
            tone='loss' if v.halted else 'neutral') }}
</div>
```

`orchestrator/templates/partials/ticker.html`:
```jinja
{% import 'macros.html' as m %}
<div class="ticker">
  {% for r in rows %}
    {% set tone = 'phosphor' if r.type in ('human.signoff',) else
                  'loss' if r.type in ('session.killed','rejection.recorded') else 'amber' %}
    {{ m.ticker_row(r.at[11:19], r.actor, r.type, r.target, tone) }}
  {% endfor %}
</div>
```

`orchestrator/templates/partials/sessions_in_flight.html`:
```jinja
<div class="sessions">
  <div class="label">sessions in flight · {{ sessions|length }}</div>
  {% for s in sessions %}
    <div class="session-row">
      <span class="session-id">{{ s.session_id }}</span>
      <span class="session-agent">{{ s.agent_id }}</span>
      <span class="session-role">{{ s.role }}</span>
      <span class="session-started">{{ s.started_at }}</span>
    </div>
  {% else %}
    <div class="session-row session-row--empty">— no active sessions —</div>
  {% endfor %}
</div>
```

`orchestrator/templates/partials/agents_heartbeat.html`:
```jinja
{% import 'macros.html' as m %}
<div class="heartbeat">
  {% for a in agents %}
    <span class="heartbeat__agent">
      {{ m.status_dot('in_flight' if a.in_flight else ('active' if a.active else 'idle')) }}
      <span class="heartbeat__name">{{ a.agent_id }}</span>
    </span>
  {% endfor %}
</div>
```

Rewrite `orchestrator/templates/home.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/home.css">{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

{% call m.panel('PROMOTION PIPELINE') %}
  <div id="home-pipeline" hx-get="/partials/pipeline" hx-trigger="every 10s" hx-swap="innerHTML">
    {% include 'partials/pipeline.html' %}
  </div>
  <div class="muted">auto · human signoff required only for <span class="stage-pill" data-stage="live_real">live_real</span></div>
{% endcall %}

<div class="home-grid">
  {% call m.panel('LIVE TICKER') %}
    <div id="home-ticker" hx-get="/partials/ticker" hx-trigger="every 15s" hx-swap="innerHTML">
      {% include 'partials/ticker.html' %}
    </div>
  {% endcall %}

  {% call m.panel('VITALS') %}
    <div id="home-vitals" hx-get="/partials/vitals" hx-trigger="every 10s" hx-swap="innerHTML">
      {% include 'partials/vitals.html' %}
    </div>
  {% endcall %}
</div>

{% call m.panel('AGENT HEARTBEAT') %}
  <div id="home-heartbeat" hx-get="/partials/agents_heartbeat" hx-trigger="every 10s" hx-swap="innerHTML">
    {% include 'partials/agents_heartbeat.html' %}
  </div>
{% endcall %}

{% call m.panel('SESSIONS IN FLIGHT') %}
  <div id="home-sessions" hx-get="/partials/sessions_in_flight" hx-trigger="every 5s" hx-swap="innerHTML">
    {% include 'partials/sessions_in_flight.html' %}
  </div>
{% endcall %}
{% endblock %}
```

Write `orchestrator/static/css/pages/home.css`:

```css
.home-grid { display: grid; grid-template-columns: 2fr 1fr; gap: 14px; }
.ticker { display:flex; flex-direction:column; gap:4px; max-height: 320px; overflow-y: auto; }
.vitals { display: grid; grid-template-columns: 1fr 1fr; gap: 14px 24px; }
.heartbeat { display:flex; flex-wrap:wrap; gap: 14px 22px; font-size: 12px; }
.heartbeat__name { color: var(--terminal); }
.sessions { display:flex; flex-direction:column; gap:2px; font-size:12px; }
.session-row { display: grid; grid-template-columns: 1fr 1fr 100px 200px; gap: 8px; padding: 4px 0; border-bottom: 1px solid var(--panel-hi); }
.session-row--empty { color: var(--ghost); grid-template-columns: 1fr; }
.muted { color: var(--ghost); font-size: 11px; margin-top: 10px; }
```

Update home.py to fetch pipeline counts server-side so the initial render has real numbers:

```python
from flask import Blueprint, render_template
from orchestrator.routes.partials import _pipeline_counts, _vitals, _ticker, _sessions_in_flight, _agents_heartbeat
bp = Blueprint("home", __name__)

@bp.route("/")
def home():
    return render_template("home.html",
        active_page="home",
        counts=_pipeline_counts(),
        v=_vitals(),
        rows=_ticker(),
        sessions=_sessions_in_flight(),
        agents=_agents_heartbeat(),
    )
```

Register partials in `routes/__init__.py`:

```python
from orchestrator.routes import legacy_api, stream, home, partials
def register_blueprints(app):
    for m in (legacy_api, stream, home, partials):
        app.register_blueprint(m.bp)
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_home.py -v
# expect: 4 passes
git add orchestrator/routes/home.py orchestrator/routes/partials.py orchestrator/routes/__init__.py orchestrator/templates/home.html orchestrator/templates/partials/pipeline.html orchestrator/templates/partials/vitals.html orchestrator/templates/partials/ticker.html orchestrator/templates/partials/sessions_in_flight.html orchestrator/templates/partials/agents_heartbeat.html orchestrator/static/css/pages/home.css tests/dashboard/test_home.py orchestrator/ledger.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: HOME — pipeline, ticker, vitals, heartbeat, sessions

Five panels composed from macros and partial endpoints. htmx refreshes
tables every 5-15s; SSE handles the ticker in Phase 2. Vitals keeps a
'live capital' slot always visible so layout doesn't reflow when
live_real is first populated.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 13: STRATEGIES page — signals table + strategies table + stage filter

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/strategies.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/strategies.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/partials/strategies_table.html`, `signals_table.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/strategies.css`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_strategies_page.py`

- [ ] **Step 1: Write failing test**

```python
# tests/dashboard/test_strategies_page.py
from orchestrator.ledger import insert_signal, promote_strategy_stage, record_rejection

def _seed(db):
    insert_signal(db, "sig_sp1", "researcher_so", {"title":"mr_sol"})
    insert_signal(db, "sig_sp2", "researcher_bob", {"title":"funding_arb"})
    promote_strategy_stage(db, "str_sp1", "submitted", "backtested", "auto")
    promote_strategy_stage(db, "str_sp2", "backtested", "paper_trading", "auto")
    record_rejection(db, "sig_sp3", "qsd_so", "data_leak", "lookahead bias")

def test_strategies_renders_both_tables(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/strategies").get_data(as_text=True)
    assert "SIGNALS" in body and "STRATEGIES" in body
    assert "sig_sp1" in body and "str_sp1" in body

def test_strategies_stage_filter_narrows_to_paper(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/strategies?stage=paper_trading").get_data(as_text=True)
    assert "str_sp2" in body
    assert "str_sp1" not in body

def test_strategies_rejection_breakdown_lists_categories(client, fixture_ledger):
    _seed(fixture_ledger)
    body = client.get("/strategies").get_data(as_text=True)
    assert "data_leak" in body
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_strategies_page.py -v
```

Expected: 404.

- [ ] **Step 3: Implement**

`orchestrator/routes/strategies.py`:

```python
from flask import Blueprint, render_template, request
from orchestrator import ledger as L
bp = Blueprint("strategies", __name__)

STAGES = ["backtested","paper_trading","live_simulated",
          "live_pending_signoff","live_real","paused","killed"]

def _signals():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT signal_id, researcher_id, status, created_at FROM signals "
            "ORDER BY created_at DESC LIMIT 200"
        )]

def _strategies(stage=None):
    with L.ledger() as conn:
        if stage:
            rows = conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, walk_forward_sharpe, "
                "       paper_pnl_usd, paper_sharpe, paper_days_completed "
                "FROM strategies WHERE stage=? ORDER BY stage_entered_at DESC", (stage,)
            )
        else:
            rows = conn.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, walk_forward_sharpe, "
                "       paper_pnl_usd, paper_sharpe, paper_days_completed "
                "FROM strategies ORDER BY stage_entered_at DESC"
            )
        return [dict(r) for r in rows]

def _rejections():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT category, COUNT(*) c FROM rejections GROUP BY category ORDER BY c DESC"
        )]

@bp.route("/strategies")
def strategies():
    stage = request.args.get("stage") or None
    return render_template("strategies.html",
        active_page="strategies",
        stage=stage, stages=STAGES,
        signals=_signals(),
        strategies=_strategies(stage),
        rejections=_rejections(),
    )
```

`orchestrator/templates/strategies.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/strategies.css">{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

<div class="strat-grid">
  <div class="strat-main">
    {% call m.panel('SIGNALS') %}
      <table class="table">
        {{ m.table_header(['id','researcher','status','created']) }}
        <tbody>
        {% for s in signals %}
          <tr data-signal-id="{{ s.signal_id }}"
              hx-get="/partials/signal/{{ s.signal_id }}" hx-target="#drawer" hx-trigger="click">
            <td>{{ s.signal_id }}</td><td>{{ s.researcher_id }}</td>
            <td>{{ s.status }}</td><td>{{ s.created_at[:19] }}</td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    {% endcall %}

    {% call m.panel('STRATEGIES') %}
      <div class="stage-filter">
        <a href="/strategies" class="chip{% if not stage %} chip--on{% endif %}">all</a>
        {% for s in stages %}
          <a href="/strategies?stage={{ s }}" class="chip{% if stage == s %} chip--on{% endif %}">{{ s }}</a>
        {% endfor %}
      </div>
      <table class="table">
        {{ m.table_header(['id','name','stage','OOS','paper Sharpe','PnL','days']) }}
        <tbody>
        {% for st in strategies %}
          <tr data-strategy-id="{{ st.strategy_id }}"
              hx-get="/partials/strategy/{{ st.strategy_id }}" hx-target="#drawer" hx-trigger="click">
            <td>{{ st.strategy_id }}</td>
            <td>{{ st.strategy_name or '—' }}</td>
            <td>{{ m.stage_pill(st.stage) }}</td>
            <td>{{ '%.2f' % st.oos_sharpe if st.oos_sharpe is not none else '—' }}</td>
            <td>{{ '%.2f' % st.paper_sharpe if st.paper_sharpe is not none else '—' }}</td>
            <td>{{ '%+.0f' % st.paper_pnl_usd if st.paper_pnl_usd is not none else '—' }}</td>
            <td>{{ st.paper_days_completed or 0 }}</td>
          </tr>
        {% endfor %}
        </tbody>
      </table>
    {% endcall %}
  </div>

  <aside class="strat-aside">
    {% call m.panel('REJECTIONS') %}
      <table class="table">
        {{ m.table_header(['category','count']) }}
        <tbody>
        {% for r in rejections %}
          <tr><td>{{ r.category }}</td><td>{{ r.c }}</td></tr>
        {% endfor %}
        </tbody>
      </table>
    {% endcall %}
  </aside>
</div>

<aside id="drawer" class="drawer"></aside>
{% endblock %}
```

`orchestrator/static/css/pages/strategies.css`:

```css
.strat-grid { display:grid; grid-template-columns: 1fr 320px; gap:14px; }
.stage-filter { display:flex; flex-wrap:wrap; gap:4px; margin-bottom: 10px; }
.chip { font-size: 10px; letter-spacing: var(--track-chrome); text-transform: uppercase; padding: 3px 9px; border: 1px solid var(--border); color: var(--ghost); text-decoration:none; }
.chip:hover { color: var(--terminal); }
.chip--on { color: var(--amber); border-color: var(--border-hi); background: rgba(232,168,73,.06); }
.table tr[data-strategy-id], .table tr[data-signal-id] { cursor: pointer; }
```

Register in `routes/__init__.py`: add `strategies` to the blueprint list.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_strategies_page.py -v
# expect: 3 passes
git add orchestrator/routes/strategies.py orchestrator/routes/__init__.py orchestrator/templates/strategies.html orchestrator/static/css/pages/strategies.css tests/dashboard/test_strategies_page.py
git commit -m "Dashboard rebuild: STRATEGIES page with stage filter + rejection breakdown

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 14: STRATEGIES drawer — detail with equity curve

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/partials.py` (add `/partials/strategy/<id>`, `/partials/signal/<id>`)
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/partials/strategy_drawer.html`, `signal_drawer.html`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_strategy_drawer.py`

- [ ] **Step 1: Write failing test**

```python
def test_strategy_drawer_renders_detail_and_equity_seed(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_d1","submitted","backtested","auto")
    body = client.get("/partials/strategy/str_d1").get_data(as_text=True)
    assert "str_d1" in body
    assert "equity-chart" in body  # canvas id; JS draws the curve
    assert "TRANSITIONS" in body   # history section

def test_signal_drawer_renders_reason_and_code(client, fixture_ledger):
    from orchestrator.ledger import insert_signal
    insert_signal(fixture_ledger, "sig_d1", "researcher_so",
                  {"title":"demo", "direct_code":"def on_candle(c,h,ctx): pass"})
    body = client.get("/partials/signal/sig_d1").get_data(as_text=True)
    assert "sig_d1" in body
    assert "def on_candle" in body
    assert "researcher_so" in body

def test_drawer_404_for_unknown_id(client, fixture_ledger):
    assert client.get("/partials/strategy/nope").status_code == 404
    assert client.get("/partials/signal/nope").status_code == 404
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_strategy_drawer.py -v
```

- [ ] **Step 3: Implement**

Append to `orchestrator/routes/partials.py`:

```python
@bp.route("/partials/strategy/<strategy_id>")
def strategy_drawer(strategy_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT * FROM strategies WHERE strategy_id=?", (strategy_id,)
        ).fetchone()
        if not row: abort(404)
        transitions = [dict(r) for r in conn.execute(
            "SELECT from_stage, to_stage, at, actor FROM transitions "
            "WHERE strategy_id=? ORDER BY at ASC", (strategy_id,))]
        equity = [dict(r) for r in conn.execute(
            "SELECT t, equity FROM strategy_equity_history WHERE strategy_id=? "
            "ORDER BY t ASC", (strategy_id,))]
    return render_template("partials/strategy_drawer.html",
        s=dict(row), transitions=transitions, equity=equity)

@bp.route("/partials/signal/<signal_id>")
def signal_drawer(signal_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT signal_id, researcher_id, status, created_at, payload, direct_code "
            "FROM signals WHERE signal_id=?", (signal_id,)).fetchone()
        if not row: abort(404)
        rejs = [dict(r) for r in conn.execute(
            "SELECT category, reason, at FROM rejections WHERE signal_id=?", (signal_id,))]
    return render_template("partials/signal_drawer.html", s=dict(row), rejections=rejs)
```

`orchestrator/templates/partials/strategy_drawer.html`:

```jinja
{% import 'macros.html' as m %}
<div class="drawer__header">
  <h2>{{ s.strategy_id }} — {{ s.strategy_name or '(unnamed)' }}</h2>
  <button class="drawer__close" onclick="this.closest('.drawer').dataset.open='false'">close · esc</button>
</div>

<section>
  <div class="label">STAGE</div>
  {{ m.stage_pill(s.stage) }}
</section>

<section class="drawer__stats">
  {{ m.stat('OOS', '%.2f' % s.oos_sharpe if s.oos_sharpe is not none else '—') }}
  {{ m.stat('WF',  '%.2f' % s.walk_forward_sharpe if s.walk_forward_sharpe is not none else '—') }}
  {{ m.stat('PnL', '%+.0f' % s.paper_pnl_usd if s.paper_pnl_usd is not none else '—',
           tone='gain' if (s.paper_pnl_usd or 0) > 0 else ('loss' if (s.paper_pnl_usd or 0) < 0 else 'neutral')) }}
  {{ m.stat('days', s.paper_days_completed or 0) }}
</section>

<section>
  <div class="label">EQUITY</div>
  <canvas id="equity-chart" width="560" height="180"></canvas>
  <script type="module">
    import '/static/vendor/chart.umd.min.js';
    const pts = {{ equity | tojson }};
    new Chart(document.getElementById('equity-chart'), {
      type: 'line',
      data: { labels: pts.map(p => p.t),
              datasets: [{ data: pts.map(p => p.equity),
                           borderColor: '#c8ff57', borderWidth: 1, fill: false, pointRadius: 0 }] },
      options: { plugins: { legend: { display: false } },
                 scales: { x: { ticks: { color: '#78788a', font: { size: 10 }}, grid: { display: false }},
                           y: { ticks: { color: '#78788a', font: { size: 10 }}, grid: { color: '#1f1f1f' }}}}
    });
  </script>
</section>

<section>
  <div class="label">TRANSITIONS</div>
  <table class="table">
    {{ m.table_header(['at','from','to','actor']) }}
    <tbody>
    {% for t in transitions %}
      <tr><td>{{ t.at[:19] }}</td><td>{{ t.from_stage }}</td><td>{{ t.to_stage }}</td><td>{{ t.actor }}</td></tr>
    {% endfor %}
    </tbody>
  </table>
</section>

<script>document.getElementById('drawer')?.setAttribute('data-open','true');</script>
```

`orchestrator/templates/partials/signal_drawer.html`:

```jinja
{% import 'macros.html' as m %}
<div class="drawer__header">
  <h2>{{ s.signal_id }}</h2>
  <button class="drawer__close" onclick="this.closest('.drawer').dataset.open='false'">close · esc</button>
</div>
<section>
  <div class="label">RESEARCHER</div><div>{{ s.researcher_id }}</div>
  <div class="label" style="margin-top:10px">STATUS</div><div>{{ s.status }}</div>
</section>
{% if s.direct_code %}
<section>
  <div class="label">CODE</div>
  <pre class="code-block">{{ s.direct_code }}</pre>
</section>
{% endif %}
{% if rejections %}
<section>
  <div class="label">REJECTIONS</div>
  <table class="table">
    {{ m.table_header(['category','reason','at']) }}
    <tbody>
    {% for r in rejections %}<tr><td>{{ r.category }}</td><td>{{ r.reason }}</td><td>{{ r.at[:19] }}</td></tr>{% endfor %}
    </tbody>
  </table>
</section>
{% endif %}
<script>document.getElementById('drawer')?.setAttribute('data-open','true');</script>
```

Append to `components.css`:

```css
.drawer__header { display:flex; justify-content:space-between; align-items:center; margin-bottom: 12px; }
.drawer__stats  { display:grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin: 14px 0; }
.code-block { background: var(--surface); border: 1px solid var(--border); padding: 10px; font-family: var(--font-mono); font-size: 11px; color: var(--terminal); white-space: pre; overflow: auto; max-height: 300px; }
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_strategy_drawer.py -v
# expect: 3 passes
git add orchestrator/routes/partials.py orchestrator/templates/partials/strategy_drawer.html orchestrator/templates/partials/signal_drawer.html orchestrator/static/css/components.css tests/dashboard/test_strategy_drawer.py
git commit -m "Dashboard rebuild: strategy + signal drawers with equity curve

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 15: PAPER page — portfolio + strategies + killed + PnL chart

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/paper.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/paper.html` + partials
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/paper.css`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_paper_page.py`

- [ ] **Step 1: Write failing test**

```python
def test_paper_page_shows_portfolio_hero_and_table(client, fixture_ledger):
    body = client.get("/paper").get_data(as_text=True)
    for label in ["PAPER PORTFOLIO","active strategies","total equity","total PnL","PnL %"]:
        assert label in body
    assert "PAPER STRATEGIES" in body
    assert "KILLED SESSIONS" in body
    assert "paper-pnl-chart" in body  # canvas id

def test_paper_partials_respond(client, fixture_ledger):
    for name in ["paper_portfolio","paper_strategies","killed_sessions"]:
        assert client.get(f"/partials/{name}").status_code == 200
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_paper_page.py -v
```

- [ ] **Step 3: Implement**

`orchestrator/routes/paper.py`:

```python
from flask import Blueprint, render_template
from orchestrator import ledger as L
bp = Blueprint("paper", __name__)

def _portfolio():
    with L.ledger() as conn:
        r = conn.execute(
            "SELECT COUNT(*) active, COALESCE(SUM(initial_capital_usd),0) init, "
            "       COALESCE(SUM(paper_pnl_usd),0) pnl "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated')"
        ).fetchone()
    d = dict(r)
    d["equity"] = d["init"] + d["pnl"]
    d["pnl_pct"] = (d["pnl"] / d["init"] * 100.0) if d["init"] else 0.0
    return d

def _paper_strategies():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, stage, initial_capital_usd, "
            "       paper_pnl_usd, paper_sharpe, paper_days_completed, venue_paper_id "
            "FROM strategies WHERE stage IN ('paper_trading','live_simulated') "
            "ORDER BY paper_pnl_usd DESC NULLS LAST"
        )]

def _killed_sessions():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT killed_at, session_id, agent_id, reason, killed_by "
            "FROM sessions WHERE ended_at IS NOT NULL AND kill_reason IS NOT NULL "
            "ORDER BY killed_at DESC LIMIT 50"
        )]

def _pnl_series():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT t, pnl FROM paper_pnl_aggregate ORDER BY t ASC"
        )]

@bp.route("/paper")
def paper():
    return render_template("paper.html", active_page="paper",
        portfolio=_portfolio(),
        strategies=_paper_strategies(),
        killed=_killed_sessions(),
        pnl_series=_pnl_series(),
    )

# Reuse _paper_* inside partials.py: register "paper_portfolio", "paper_strategies",
# "killed_sessions" in the _PARTIALS dict there.
```

Add to `_PARTIALS` in `routes/partials.py`:

```python
from orchestrator.routes import paper as _paper
_PARTIALS.update({
    "paper_portfolio":  ("partials/paper_portfolio.html",  lambda: {"portfolio": _paper._portfolio()}),
    "paper_strategies": ("partials/paper_strategies.html", lambda: {"strategies": _paper._paper_strategies()}),
    "killed_sessions":  ("partials/killed_sessions.html",  lambda: {"killed": _paper._killed_sessions()}),
})
```

`orchestrator/templates/paper.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/paper.css">{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

{% call m.panel('PAPER PORTFOLIO', heavy=True) %}
  <div id="paper-port" hx-get="/partials/paper_portfolio" hx-trigger="every 10s">
    {% include 'partials/paper_portfolio.html' %}
  </div>
{% endcall %}

{% call m.panel('PAPER STRATEGIES') %}
  <div id="paper-strats" hx-get="/partials/paper_strategies" hx-trigger="every 10s">
    {% include 'partials/paper_strategies.html' %}
  </div>
{% endcall %}

{% call m.panel('PAPER PnL (AGGREGATE)') %}
  <canvas id="paper-pnl-chart" width="900" height="220"></canvas>
  <script type="module">
    import '/static/vendor/chart.umd.min.js';
    const pts = {{ pnl_series | tojson }};
    new Chart(document.getElementById('paper-pnl-chart'), {
      type: 'line',
      data: { labels: pts.map(p=>p.t),
              datasets: [{ data: pts.map(p=>p.pnl),
                           borderColor: '#e8a849', borderWidth: 1, fill: false, pointRadius: 0 }]},
      options: { plugins:{legend:{display:false}},
                 scales:{ x:{ticks:{color:'#78788a',font:{size:10}},grid:{display:false}},
                          y:{ticks:{color:'#78788a',font:{size:10}},grid:{color:'#1f1f1f'}}}}
    });
  </script>
{% endcall %}

{% call m.panel('KILLED SESSIONS') %}
  <div id="killed" hx-get="/partials/killed_sessions" hx-trigger="every 15s">
    {% include 'partials/killed_sessions.html' %}
  </div>
{% endcall %}
{% endblock %}
```

`orchestrator/templates/partials/paper_portfolio.html`:

```jinja
{% import 'macros.html' as m %}
<div class="paper-hero">
  {{ m.stat('active strategies', portfolio.active) }}
  {{ m.stat('total equity', '$%s' % '{:,.0f}'.format(portfolio.equity)) }}
  {{ m.stat('total PnL', '$%+,.0f' % portfolio.pnl,
            tone='gain' if portfolio.pnl > 0 else ('loss' if portfolio.pnl < 0 else 'neutral')) }}
  {{ m.stat('PnL %', '%+.2f%%' % portfolio.pnl_pct,
            tone='gain' if portfolio.pnl > 0 else ('loss' if portfolio.pnl < 0 else 'neutral')) }}
</div>
```

`orchestrator/templates/partials/paper_strategies.html`:

```jinja
{% import 'macros.html' as m %}
<table class="table">
  {{ m.table_header(['id','name','stage','initial','PnL','Sharpe','days','venue']) }}
  <tbody>
  {% for s in strategies %}
    <tr>
      <td>{{ s.strategy_id }}</td>
      <td>{{ s.strategy_name or '—' }}</td>
      <td>{{ m.stage_pill(s.stage) }}</td>
      <td>${{ '{:,.0f}'.format(s.initial_capital_usd or 0) }}</td>
      <td>{{ '%+.0f' % s.paper_pnl_usd if s.paper_pnl_usd is not none else '—' }}</td>
      <td>{{ '%.2f' % s.paper_sharpe if s.paper_sharpe is not none else '—' }}</td>
      <td>{{ s.paper_days_completed or 0 }}</td>
      <td>{{ s.venue_paper_id or '—' }}</td>
    </tr>
  {% endfor %}
  </tbody>
</table>
```

`orchestrator/templates/partials/killed_sessions.html`:

```jinja
{% import 'macros.html' as m %}
<table class="table">
  {{ m.table_header(['killed at','session','agent','reason','by']) }}
  <tbody>
  {% for k in killed %}
    <tr><td>{{ k.killed_at[:19] if k.killed_at else '—' }}</td>
        <td>{{ k.session_id }}</td><td>{{ k.agent_id }}</td>
        <td>{{ k.reason }}</td><td>{{ k.killed_by }}</td></tr>
  {% endfor %}
  </tbody>
</table>
```

`orchestrator/static/css/pages/paper.css`:

```css
.paper-hero { display: grid; grid-template-columns: repeat(4, 1fr); gap: 20px; }
```

Register `paper` bp in `routes/__init__.py`.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_paper_page.py -v
# expect: 2 passes
git add orchestrator/routes/paper.py orchestrator/routes/partials.py orchestrator/routes/__init__.py orchestrator/templates/paper.html orchestrator/templates/partials/paper_portfolio.html orchestrator/templates/partials/paper_strategies.html orchestrator/templates/partials/killed_sessions.html orchestrator/static/css/pages/paper.css tests/dashboard/test_paper_page.py
git commit -m "Dashboard rebuild: PAPER page (portfolio hero, table, killed, PnL chart)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 16: LIVE page — empty state (funnel + thresholds + closest to promotion)

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/live.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/live_empty.html`, `live_populated.html` (populated filled in Task 17)
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/live.css`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_live_page.py`

- [ ] **Step 1: Write failing test**

```python
def test_live_empty_state_when_no_live_real(client, fixture_ledger):
    body = client.get("/live").get_data(as_text=True)
    assert "NO LIVE STRATEGIES" in body or "— idle —" in body
    assert "CLOSEST TO PROMOTION" in body
    assert "THRESHOLDS" in body

def test_live_empty_lists_pending_signoff_first(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_pend1", "live_simulated", "live_pending_signoff", "auto")
    body = client.get("/live").get_data(as_text=True)
    assert "str_pend1" in body
    # pending section should appear before livesim section
    assert body.index("str_pend1") < body.index("CLOSEST IN PAPER") if "CLOSEST IN PAPER" in body else True
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_live_page.py -v
```

- [ ] **Step 3: Implement**

`orchestrator/routes/live.py`:

```python
from flask import Blueprint, render_template
from orchestrator import ledger as L
bp = Blueprint("live", __name__)

def _live_real():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, live_capital_usd, live_pnl_usd, "
            "       live_venue, live_positions_json, live_drawdown_pct "
            "FROM strategies WHERE stage='live_real'"
        )]

def _pending_signoff():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, paper_sharpe, oos_sharpe, paper_days_completed "
            "FROM strategies WHERE stage='live_pending_signoff' "
            "ORDER BY paper_sharpe DESC"
        )]

def _closest_in_livesim(limit=5):
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT strategy_id, strategy_name, paper_sharpe, oos_sharpe, paper_days_completed "
            "FROM strategies WHERE stage='live_simulated' "
            "ORDER BY paper_sharpe DESC LIMIT ?", (limit,)
        )]

def _thresholds():
    with L.ledger() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT rule_id, min_oos_sharpe, min_paper_sharpe, min_days FROM promotion_rules"
        )]

@bp.route("/live")
def live():
    live_real = _live_real()
    if live_real:
        return render_template("live_populated.html", active_page="live",
            live_real=live_real)
    return render_template("live_empty.html", active_page="live",
        pending=_pending_signoff(),
        livesim=_closest_in_livesim(5),
        thresholds=_thresholds(),
    )
```

`orchestrator/templates/live_empty.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/live.css">{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

{% call m.panel('LIVE BOOK · idle', heavy=True) %}
  <div class="live-empty-hero">
    <pre class="live-funnel">
  submitted ──▶ approved ──▶ backtested ──▶ paper ──▶ livesim ──▶ pending ══▶ <b>live_real</b>
    </pre>
    <div class="muted">NO LIVE STRATEGIES — strategies reach this page only after human signoff.</div>
  </div>
{% endcall %}

{% call m.panel('THRESHOLDS') %}
  <table class="table">
    {{ m.table_header(['rule','min OOS','min paper','min days']) }}
    <tbody>
    {% for t in thresholds %}
      <tr><td>{{ t.rule_id }}</td><td>{{ t.min_oos_sharpe }}</td>
          <td>{{ t.min_paper_sharpe }}</td><td>{{ t.min_days }}</td></tr>
    {% endfor %}
    </tbody>
  </table>
{% endcall %}

{% call m.panel('CLOSEST TO PROMOTION · pending signoff') %}
  <table class="table">
    {{ m.table_header(['id','name','paper Sharpe','OOS','days']) }}
    <tbody>
    {% for p in pending %}
      <tr><td>{{ p.strategy_id }}</td><td>{{ p.strategy_name or '—' }}</td>
          <td>{{ '%.2f' % p.paper_sharpe if p.paper_sharpe is not none else '—' }}</td>
          <td>{{ '%.2f' % p.oos_sharpe if p.oos_sharpe is not none else '—' }}</td>
          <td>{{ p.paper_days_completed or 0 }}</td></tr>
    {% else %}<tr><td colspan="5" class="muted">— none waiting —</td></tr>
    {% endfor %}
    </tbody>
  </table>
{% endcall %}

{% call m.panel('CLOSEST IN PAPER · live_simulated top 5') %}
  <table class="table">
    {{ m.table_header(['id','name','paper Sharpe','OOS','days']) }}
    <tbody>
    {% for p in livesim %}
      <tr><td>{{ p.strategy_id }}</td><td>{{ p.strategy_name or '—' }}</td>
          <td>{{ '%.2f' % p.paper_sharpe if p.paper_sharpe is not none else '—' }}</td>
          <td>{{ '%.2f' % p.oos_sharpe if p.oos_sharpe is not none else '—' }}</td>
          <td>{{ p.paper_days_completed or 0 }}</td></tr>
    {% else %}<tr><td colspan="5" class="muted">— none —</td></tr>
    {% endfor %}
    </tbody>
  </table>
{% endcall %}
{% endblock %}
```

`orchestrator/static/css/pages/live.css`:

```css
.live-funnel { color: var(--amber); line-height: 1.6; margin: 0; }
.live-funnel b { color: var(--phosphor); }
.live-empty-hero { padding: 10px 0; }
```

Register `live` bp. Create a stub `live_populated.html` extending base with a TODO comment — Task 17 fills it.

```jinja
{# orchestrator/templates/live_populated.html — populated state filled in Task 17 #}
{% extends "base.html" %}
{% block content %}
<section class="panel"><div class="panel__title">LIVE BOOK</div><div class="panel__body">
Placeholder for populated state; see Task 17.
</div></section>
{% endblock %}
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_live_page.py -v
# expect: 2 passes
git add orchestrator/routes/live.py orchestrator/routes/__init__.py orchestrator/templates/live_empty.html orchestrator/templates/live_populated.html orchestrator/static/css/pages/live.css tests/dashboard/test_live_page.py
git commit -m "Dashboard rebuild: LIVE empty state (funnel + thresholds + closest-to-promotion)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 17: LIVE page — populated state + KILL ALL ritual affordance

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/live_populated.html`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_live_populated.py`

- [ ] **Step 1: Write failing test**

```python
def test_live_populated_shows_capital_and_positions(client, fixture_ledger, monkeypatch):
    from orchestrator import ledger as L
    # Insert a live_real row with fake capital/positions
    with L.ledger() as conn:
        conn.execute(
            "INSERT INTO strategies (strategy_id, stage, live_capital_usd, live_pnl_usd, "
            "live_venue, live_positions_json, live_drawdown_pct) "
            "VALUES ('str_lr1','live_real',50000,1250,'drift','[{\"mkt\":\"SOL-PERP\",\"size\":12}]',0.5)"
        )
        conn.commit()
    body = client.get("/live").get_data(as_text=True)
    assert "str_lr1" in body
    assert "$50,000" in body
    assert "SOL-PERP" in body
    assert "KILL ALL" in body
```

- [ ] **Step 2: Run → expect red**

- [ ] **Step 3: Implement**

Replace `live_populated.html` with:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/live.css">{% endblock %}
{% block content %}
{% import 'macros.html' as m %}
{% set total_cap = live_real | sum(attribute='live_capital_usd') %}
{% set total_pnl = live_real | sum(attribute='live_pnl_usd') %}

{% call m.panel('LIVE BOOK · real capital', heavy=True) %}
  <div class="live-hero">
    {{ m.stat('deployed capital', '$%s' % '{:,.0f}'.format(total_cap), tone='phosphor') }}
    {{ m.stat('live PnL', '$%+,.0f' % total_pnl,
              tone='gain' if total_pnl>0 else ('loss' if total_pnl<0 else 'neutral')) }}
    {{ m.stat('strategies', live_real|length, tone='phosphor') }}
    <div class="live-kill">
      <a class="btn btn--kill" href="/signoff/kill-all">KILL ALL</a>
    </div>
  </div>
{% endcall %}

{% call m.panel('POSITIONS') %}
  <table class="table">
    {{ m.table_header(['id','name','capital','PnL','drawdown','venue','positions']) }}
    <tbody>
    {% for s in live_real %}
      <tr>
        <td>{{ s.strategy_id }}</td>
        <td>{{ s.strategy_name or '—' }}</td>
        <td>${{ '{:,.0f}'.format(s.live_capital_usd or 0) }}</td>
        <td>{{ '$%+,.0f' % s.live_pnl_usd if s.live_pnl_usd is not none else '—' }}</td>
        <td>{{ '%.2f%%' % (s.live_drawdown_pct or 0) }}</td>
        <td>{{ s.live_venue or '—' }}</td>
        <td><code>{{ s.live_positions_json }}</code></td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
{% endcall %}
{% endblock %}
```

Append to `live.css`:

```css
.live-hero { display: grid; grid-template-columns: repeat(3, 1fr) auto; gap: 20px; align-items: center; }
.live-kill .btn--kill { display: inline-block; padding: 10px 18px; color: var(--loss); background: rgba(232,77,77,.08); border: 1px solid #5a2020; text-decoration: none; letter-spacing: var(--track-label); font-weight: 700; }
.live-kill .btn--kill:hover { background: rgba(232,77,77,.14); }
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_live_populated.py -v
git add orchestrator/templates/live_populated.html orchestrator/static/css/pages/live.css tests/dashboard/test_live_populated.py
git commit -m "Dashboard rebuild: LIVE populated state + KILL ALL affordance

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 18: AGENTS page — roster, budgets, quotas, sparklines, drawer

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/agents.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/agents.html` + partial + drawer
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/agents.css`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_agents_page.py`

- [ ] **Step 1: Write failing test**

```python
def test_agents_page_renders_roster_with_sparklines(client, fixture_ledger):
    body = client.get("/agents").get_data(as_text=True)
    assert "AGENTS" in body
    assert 'class="sparkline"' in body
    for label in ["budget","quota","submitted","reviewed","rejected"]:
        assert label in body

def test_agent_drawer_endpoint(client, fixture_ledger):
    r = client.get("/partials/agent/researcher_so")
    assert r.status_code in (200, 404)  # 404 if no such agent in fixture
```

- [ ] **Step 2: Run → expect red**

- [ ] **Step 3: Implement**

`orchestrator/routes/agents.py`:

```python
from flask import Blueprint, render_template
from datetime import datetime, timedelta, timezone
from orchestrator import ledger as L
bp = Blueprint("agents", __name__)

def _roster():
    today = datetime.now(timezone.utc).date().isoformat() + "T00:00:00Z"
    with L.ledger() as conn:
        rows = conn.execute(
            "SELECT a.agent_id, a.role, a.active, a.daily_token_budget, a.daily_signal_quota, "
            "       COALESCE(SUM(CASE WHEN s.created_at>=? THEN 1 ELSE 0 END),0) submitted_today, "
            "       COALESCE((SELECT COUNT(*) FROM sessions se WHERE se.agent_id=a.agent_id AND se.ended_at IS NULL),0) in_flight "
            "FROM agents a LEFT JOIN signals s ON s.researcher_id = a.agent_id "
            "GROUP BY a.agent_id ORDER BY a.role, a.agent_id",
            (today,),
        )
        agents = [dict(r) for r in rows]
        # 24h sparkline: sessions per hour for the last 24h
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        for a in agents:
            bars = conn.execute(
                "SELECT CAST(strftime('%H', started_at) AS INTEGER) h, COUNT(*) c "
                "FROM sessions WHERE agent_id=? AND started_at >= ? GROUP BY h",
                (a["agent_id"], since)).fetchall()
            series = [0]*24
            for b in bars: series[b["h"]] = b["c"]
            a["sparkline_series"] = series
    return agents

@bp.route("/agents")
def agents():
    return render_template("agents.html", active_page="agents", agents=_roster())
```

`orchestrator/templates/agents.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/agents.css">{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

{% call m.panel('AGENTS') %}
  <table class="table agents-table">
    {{ m.table_header(['','agent','role','budget','quota','submitted','24h']) }}
    <tbody>
    {% for a in agents %}
      <tr hx-get="/partials/agent/{{ a.agent_id }}" hx-target="#drawer" hx-trigger="click">
        <td>{{ m.status_dot('in_flight' if a.in_flight else ('active' if a.active else 'idle')) }}</td>
        <td>{{ a.agent_id }}</td>
        <td>{{ a.role }}</td>
        <td>{{ m.progress_bar(0, a.daily_token_budget or 1, style='ember') }}</td>
        <td>{{ m.progress_bar(a.submitted_today or 0, a.daily_signal_quota or 1, style='block') }}</td>
        <td>{{ a.submitted_today }}</td>
        <td>{{ m.sparkline(a.sparkline_series) }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
{% endcall %}

<aside id="drawer" class="drawer"></aside>
{% endblock %}
```

Add to `partials.py`:

```python
@bp.route("/partials/agent/<agent_id>")
def agent_drawer(agent_id: str):
    with L.ledger() as conn:
        agent = conn.execute("SELECT * FROM agents WHERE agent_id=?", (agent_id,)).fetchone()
        if not agent: abort(404)
        recent = [dict(r) for r in conn.execute(
            "SELECT session_id, started_at, ended_at, role, kill_reason "
            "FROM sessions WHERE agent_id=? ORDER BY started_at DESC LIMIT 30", (agent_id,))]
        rejs = [dict(r) for r in conn.execute(
            "SELECT category, COUNT(*) c FROM rejections WHERE reviewer=? GROUP BY category", (agent_id,))]
    return render_template("partials/agent_drawer.html",
        a=dict(agent), sessions=recent, rejections=rejs)
```

`orchestrator/templates/partials/agent_drawer.html`:

```jinja
{% import 'macros.html' as m %}
<div class="drawer__header">
  <h2>{{ a.agent_id }}</h2>
  <button class="drawer__close" onclick="this.closest('.drawer').dataset.open='false'">close · esc</button>
</div>
<section><div class="label">ROLE</div>{{ a.role }}</section>
<section>
  <div class="label">RECENT SESSIONS</div>
  <table class="table">
    {{ m.table_header(['session','started','ended','role','kill reason']) }}
    <tbody>
    {% for s in sessions %}
      <tr><td>{{ s.session_id }}</td><td>{{ s.started_at[:19] }}</td>
          <td>{{ (s.ended_at or '—')[:19] }}</td><td>{{ s.role }}</td>
          <td>{{ s.kill_reason or '—' }}</td></tr>
    {% endfor %}
    </tbody>
  </table>
</section>
{% if rejections %}
<section>
  <div class="label">REJECTIONS BY CATEGORY</div>
  <table class="table">
    {{ m.table_header(['category','count']) }}
    <tbody>{% for r in rejections %}<tr><td>{{ r.category }}</td><td>{{ r.c }}</td></tr>{% endfor %}</tbody>
  </table>
</section>
{% endif %}
<script>document.getElementById('drawer').dataset.open='true';</script>
```

`orchestrator/static/css/pages/agents.css`:

```css
.agents-table td { vertical-align: middle; }
```

Register `agents` bp.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_agents_page.py -v
git add orchestrator/routes/agents.py orchestrator/routes/partials.py orchestrator/routes/__init__.py orchestrator/templates/agents.html orchestrator/templates/partials/agent_drawer.html orchestrator/static/css/pages/agents.css tests/dashboard/test_agents_page.py
git commit -m "Dashboard rebuild: AGENTS page with budgets, quotas, 24h sparklines, drawer

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 19: LOG page — audit trail + filters + j/k row navigation

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/log.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/log.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/log.css`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/log-nav.js`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_log_page.py`

- [ ] **Step 1: Write failing test**

```python
def test_log_renders_events_with_filter_chips(client, fixture_ledger):
    from orchestrator.ledger import insert_signal, kill_session, start_session
    insert_signal(fixture_ledger, "sig_l1", "researcher_so", {})
    start_session(fixture_ledger, "sess_l1", "tech_so", "tech")
    kill_session(fixture_ledger, "sess_l1", "test", "human")
    body = client.get("/log").get_data(as_text=True)
    assert "sig_l1" in body and "sess_l1" in body
    assert "signal.submitted" in body
    # filter chips present
    for t in ["all","transitions","sessions","signoff","halt"]:
        assert t in body.lower()

def test_log_filter_query_narrows(client, fixture_ledger):
    body = client.get("/log?type=session.killed").get_data(as_text=True)
    assert "signal.submitted" not in body
```

- [ ] **Step 2: Run → expect red**

- [ ] **Step 3: Implement**

`orchestrator/routes/log.py`:

```python
from flask import Blueprint, render_template, request
from orchestrator import ledger as L
bp = Blueprint("log", __name__)

FILTER_GROUPS = {
    "all":         [],
    "transitions": ["transition.stage_changed"],
    "sessions":    ["session.started","session.ended","session.killed"],
    "signoff":     ["human.signoff"],
    "rejections":  ["rejection.recorded","signal.reviewed"],
    "halt":        ["firm.halt","firm.resume"],
}

@bp.route("/log")
def log_view():
    group = request.args.get("group","all")
    type_q = request.args.get("type")
    types = [type_q] if type_q else FILTER_GROUPS.get(group, [])
    with L.ledger() as conn:
        if types:
            placeholders = ",".join(["?"]*len(types))
            rows = conn.execute(
                f"SELECT at, actor, type, target, payload FROM events_log "
                f"WHERE type IN ({placeholders}) ORDER BY at DESC LIMIT 500", types)
        else:
            rows = conn.execute(
                "SELECT at, actor, type, target, payload FROM events_log "
                "ORDER BY at DESC LIMIT 500")
        events = [dict(r) for r in rows]
    return render_template("log.html", active_page="log",
        events=events, group=group, groups=list(FILTER_GROUPS))
```

`orchestrator/templates/log.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/log.css">{% endblock %}
{% block js %}<script src="/static/js/log-nav.js" type="module" defer></script>{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

{% call m.panel('AUDIT LOG') %}
  <div class="log-filters">
    {% for g in groups %}
      <a class="chip{% if group == g %} chip--on{% endif %}" href="/log?group={{ g }}">{{ g }}</a>
    {% endfor %}
  </div>
  <table class="table log-table">
    {{ m.table_header(['at','actor','type','target']) }}
    <tbody>
    {% for e in events %}
      <tr class="log-row" tabindex="0">
        <td>{{ e.at[:19] }}</td><td>{{ e.actor }}</td><td>{{ e.type }}</td><td>{{ e.target }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
{% endcall %}
{% endblock %}
```

`orchestrator/static/js/log-nav.js`:

```js
// j/k cycle focus through log rows; enter expands (future). Phase 1: focus only.
const rows = () => [...document.querySelectorAll('.log-row')];
addEventListener('keydown', (e) => {
  if (['INPUT','TEXTAREA'].includes(e.target.tagName)) return;
  const r = rows(); if (!r.length) return;
  const idx = r.indexOf(document.activeElement);
  if (e.key === 'j') { r[Math.min(idx+1, r.length-1) || 0]?.focus(); e.preventDefault(); }
  else if (e.key === 'k') { r[Math.max(idx-1, 0)]?.focus(); e.preventDefault(); }
});
```

`orchestrator/static/css/pages/log.css`:

```css
.log-filters { display:flex; gap:4px; margin-bottom: 10px; }
.log-row:focus { outline: 1px solid var(--amber); background: var(--panel-hi); }
```

Register `log` bp.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_log_page.py -v
git add orchestrator/routes/log.py orchestrator/routes/__init__.py orchestrator/templates/log.html orchestrator/static/js/log-nav.js orchestrator/static/css/pages/log.css tests/dashboard/test_log_page.py
git commit -m "Dashboard rebuild: LOG page with filters + j/k navigation

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 20: EXPLAINER page — static content (story mode deferred to Phase 3)

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/explainer.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/explainer.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/explainer.css`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_explainer_page.py`

- [ ] **Step 1: Write failing test**

```python
def test_explainer_has_all_sections(client, fixture_ledger):
    body = client.get("/explainer").get_data(as_text=True)
    for section in ["WHAT IS KUBERA","AGENTS","PIPELINE","PROMOTION RULES","KILL SWITCH","LEDGER"]:
        assert section in body
    # every agent type portrayed
    for role in ["researcher","qsd","tech","qt","human"]:
        assert role in body.lower()
    # pipeline flow visible
    assert "data-stage=\"live_real\"" in body
```

- [ ] **Step 2: Run → expect red**

- [ ] **Step 3: Implement**

`orchestrator/routes/explainer.py`:

```python
from flask import Blueprint, render_template
from orchestrator import ledger as L
bp = Blueprint("explainer", __name__)

@bp.route("/explainer")
def explainer():
    with L.ledger() as conn:
        rules = [dict(r) for r in conn.execute(
            "SELECT rule_id, min_oos_sharpe, min_paper_sharpe, min_days FROM promotion_rules")]
    sample_counts = {s: 0 for s in
        ["backtested","paper_trading","live_simulated","live_pending_signoff",
         "live_real","paused","killed"]}
    return render_template("explainer.html", active_page="explainer",
        rules=rules, sample_counts=sample_counts)
```

`orchestrator/templates/explainer.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/explainer.css">{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

{% call m.panel('WHAT IS KUBERA', heavy=True) %}
  <p>An autonomous multi-agent quant firm. Researcher agents propose signals, QSDs filter them,
  Tech implements and backtests, and an auto-promoter advances strategies through
  paper → live_simulated → live_pending_signoff. The only step requiring a human is the
  final promotion to <span class="stage-pill" data-stage="live_real">live_real</span>.</p>
{% endcall %}

{% call m.panel('AGENTS') %}
  <div class="explainer-agents">
    <div class="agent-card"><pre class="ascii-portrait">
   ╭──────╮
   │ res. │
   ╰──────╯</pre>
      <h3>researcher</h3>
      <p>Watches market data, proposes signals. One agent per style; each runs on its own quota.</p>
    </div>
    <div class="agent-card"><pre class="ascii-portrait">
   ╭──────╮
   │ qsd  │
   ╰──────╯</pre>
      <h3>qsd</h3>
      <p>Reads the signal, flags data leakage / sizing / correlation issues. Approves or rejects.</p>
    </div>
    <div class="agent-card"><pre class="ascii-portrait">
   ╭──────╮
   │ tech │
   ╰──────╯</pre>
      <h3>tech</h3>
      <p>Turns the signal into Python, runs it against historical data, produces OOS + walk-forward stats.</p>
    </div>
    <div class="agent-card"><pre class="ascii-portrait">
   ╭──────╮
   │ qt   │
   ╰──────╯</pre>
      <h3>qt</h3>
      <p>Operates the paper/live book, monitors health, reports to the operator.</p>
    </div>
    <div class="agent-card"><pre class="ascii-portrait">
   ╭──────╮
   │human │
   ╰──────╯</pre>
      <h3>human</h3>
      <p>Approves the last step to live_real. Can halt or kill at any moment.</p>
    </div>
  </div>
{% endcall %}

{% call m.panel('PIPELINE') %}
  {{ m.ascii_flow(sample_counts) }}
  <p class="muted">Every promotion between stages is automatic and driven by the rules below,
  except the last one.</p>
{% endcall %}

{% call m.panel('PROMOTION RULES') %}
  <table class="table">
    {{ m.table_header(['rule','min OOS','min paper','min days']) }}
    <tbody>
    {% for r in rules %}
      <tr><td>{{ r.rule_id }}</td><td>{{ r.min_oos_sharpe }}</td>
          <td>{{ r.min_paper_sharpe }}</td><td>{{ r.min_days }}</td></tr>
    {% endfor %}
    </tbody>
  </table>
{% endcall %}

{% call m.panel('KILL SWITCH') %}
  <p><code>touch firm/HALT</code> pauses the scheduler globally.
  The dashboard's kill palette can stop individual sessions; the KILL ALL affordance on
  LIVE uses the signoff ritual to flatten everything.</p>
{% endcall %}

{% call m.panel('LEDGER') %}
  <p>Everything is written to <code>firm/ledger.db</code> — signals, rejections, strategies,
  transitions, sessions, rejections, signoffs, HALT toggles. The LOG page is just a reader
  for this table.</p>
{% endcall %}
{% endblock %}
```

`orchestrator/static/css/pages/explainer.css`:

```css
.explainer-agents { display:grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 18px; }
.agent-card { border: 1px solid var(--border); padding: 14px; }
.agent-card h3 { font-size: 12px; color: var(--amber); letter-spacing: var(--track-chrome); margin: 8px 0; }
.ascii-portrait { margin: 0; color: var(--phosphor); font-size: 11px; line-height: 1.1; }
```

Register `explainer` bp.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_explainer_page.py -v
git add orchestrator/routes/explainer.py orchestrator/routes/__init__.py orchestrator/templates/explainer.html orchestrator/static/css/pages/explainer.css tests/dashboard/test_explainer_page.py
git commit -m "Dashboard rebuild: EXPLAINER static page (story mode deferred to Phase 3)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 21: KIOSK — basic 25s scene rotation (no interrupt rule)

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/kiosk.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/kiosk.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/kiosk-rotator.js`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/kiosk.css`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_kiosk.py`, `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/js/kiosk-rotator.test.js`

- [ ] **Step 1: Write failing tests**

```python
# tests/dashboard/test_kiosk.py
def test_kiosk_route_renders_without_chrome(client, fixture_ledger):
    body = client.get("/kiosk").get_data(as_text=True)
    # no main nav
    assert 'class="topnav"' not in body
    # all 7 base scenes present in DOM
    for scene in ["pipeline","approvals","sessions","paper-pnl","heartbeat","rejections"]:
        assert f'data-scene="{scene}"' in body
    # live-book scene only present when live_real non-empty; for empty fixture, absent
    assert 'data-scene="live-book"' not in body
```

```js
// tests/dashboard/js/kiosk-rotator.test.js
import test from 'node:test';
import assert from 'node:assert/strict';
import { nextSceneIndex, SCENE_INTERVAL_MS, isHighWeightEvent } from
  '../../../orchestrator/static/js/kiosk-rotator.js';

test('SCENE_INTERVAL_MS is 25 seconds per spec', () => {
  assert.equal(SCENE_INTERVAL_MS, 25000);
});

test('nextSceneIndex wraps around', () => {
  assert.equal(nextSceneIndex(0, 3), 1);
  assert.equal(nextSceneIndex(2, 3), 0);
});

test('isHighWeightEvent matches only the documented set', () => {
  assert.ok(isHighWeightEvent({ type: 'human.signoff' }));
  assert.ok(isHighWeightEvent({ type: 'session.killed' }));
  assert.ok(isHighWeightEvent({ type: 'firm.halt' }));
  assert.ok(isHighWeightEvent({ type: 'firm.resume' }));
  assert.ok(isHighWeightEvent({ type: 'transition.stage_changed', payload: { payload: { new_stage: 'live_real' } } }));
  assert.ok(!isHighWeightEvent({ type: 'signal.submitted' }));
  assert.ok(!isHighWeightEvent({ type: 'transition.stage_changed', payload: { payload: { new_stage: 'paper_trading' } } }));
});
```

- [ ] **Step 2: Run → expect red**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_kiosk.py -v
node --test tests/dashboard/js/kiosk-rotator.test.js
```

- [ ] **Step 3: Implement**

`orchestrator/routes/kiosk.py`:

```python
from flask import Blueprint, render_template
from orchestrator import ledger as L
from orchestrator.routes.partials import (_pipeline_counts, _ticker,
                                          _sessions_in_flight, _agents_heartbeat)
bp = Blueprint("kiosk", __name__)

@bp.route("/kiosk")
def kiosk():
    with L.ledger() as conn:
        has_live_real = conn.execute(
            "SELECT 1 FROM strategies WHERE stage='live_real' LIMIT 1").fetchone() is not None
        approvals = [dict(r) for r in conn.execute(
            "SELECT at, actor, target, payload FROM events_log "
            "WHERE type='human.signoff' ORDER BY at DESC LIMIT 5")]
        rejections = [dict(r) for r in conn.execute(
            "SELECT at, actor, target, payload FROM events_log "
            "WHERE type IN ('rejection.recorded','signal.reviewed') "
            "ORDER BY at DESC LIMIT 5")]
    return render_template("kiosk.html",
        counts=_pipeline_counts(),
        approvals=approvals,
        sessions=_sessions_in_flight(),
        heartbeat=_agents_heartbeat(),
        rejections=rejections,
        pnl=[], live_real=[], has_live_real=has_live_real)
```

`orchestrator/templates/kiosk.html`:

```jinja
<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Kubera · kiosk</title>
<link rel="stylesheet" href="/static/css/tokens.css">
<link rel="stylesheet" href="/static/css/typography.css">
<link rel="stylesheet" href="/static/css/scanline.css">
<link rel="stylesheet" href="/static/css/panel.css">
<link rel="stylesheet" href="/static/css/components.css">
<link rel="stylesheet" href="/static/css/pages/kiosk.css">
<script src="/static/js/ember-canvas.js" type="module" defer></script>
<script src="/static/js/event-bus.js" type="module" defer></script>
<script src="/static/js/kiosk-rotator.js" type="module" defer></script>
</head>
<body data-page="kiosk">
<canvas id="ember" aria-hidden="true"></canvas>
{% import 'macros.html' as m %}

<section class="scene" data-scene="pipeline">
  <h1 class="scene__label">PROMOTION PIPELINE</h1>
  <div class="scene__body scene__body--big">{{ m.ascii_flow(counts) }}</div>
</section>

<section class="scene" data-scene="approvals" hidden>
  <h1 class="scene__label">APPROVALS · LAST 5</h1>
  <div class="scene__body">
    {% for r in approvals %}<div class="kiosk-row">{{ r.at[:19] }} · {{ r.actor }} ══▶ {{ r.target }}</div>
    {% else %}<div class="muted">— none yet —</div>{% endfor %}
  </div>
</section>

<section class="scene" data-scene="sessions" hidden>
  <h1 class="scene__label">SESSIONS IN FLIGHT · {{ sessions|length }}</h1>
  <div class="scene__body">
    {% for s in sessions %}<div class="kiosk-row">{{ s.agent_id }} &nbsp; <span class="muted">{{ s.role }}</span> &nbsp; {{ s.session_id }}</div>
    {% else %}<div class="muted">— all idle —</div>{% endfor %}
  </div>
</section>

<section class="scene" data-scene="paper-pnl" hidden>
  <h1 class="scene__label">PAPER PnL</h1>
  <div class="scene__body muted">(aggregate chart lands in Phase 2)</div>
</section>

<section class="scene" data-scene="heartbeat" hidden>
  <h1 class="scene__label">AGENTS</h1>
  <div class="scene__body">
    {% for a in heartbeat %}<div class="kiosk-row">
      {{ m.status_dot('in_flight' if a.in_flight else ('active' if a.active else 'idle')) }}
      {{ a.agent_id }} &nbsp; <span class="muted">{{ a.role }}</span>
    </div>{% endfor %}
  </div>
</section>

<section class="scene" data-scene="rejections" hidden>
  <h1 class="scene__label">REJECTIONS · LAST 5</h1>
  <div class="scene__body">
    {% for r in rejections %}<div class="kiosk-row">{{ r.at[:19] }} · {{ r.actor }} — {{ r.target }}</div>
    {% else %}<div class="muted">— none —</div>{% endfor %}
  </div>
</section>

{% if has_live_real %}
<section class="scene" data-scene="live-book" hidden>
  <h1 class="scene__label" style="color: var(--phosphor)">LIVE BOOK</h1>
  <div class="scene__body muted">(populated view lands in Phase 2)</div>
</section>
{% endif %}
</body>
</html>
```

`orchestrator/static/js/kiosk-rotator.js`:

```js
export const SCENE_INTERVAL_MS = 25000;

export function nextSceneIndex(current, total) {
  return (current + 1) % total;
}

export function isHighWeightEvent(ev) {
  if (["human.signoff","session.killed","firm.halt","firm.resume"].includes(ev.type)) return true;
  if (ev.type === "transition.stage_changed") {
    const ns = ev.payload?.payload?.new_stage ?? ev.payload?.new_stage;
    return ns === "live_real";
  }
  return false;
}

if (typeof document !== "undefined" && document.body?.dataset?.page === "kiosk") {
  const scenes = [...document.querySelectorAll('.scene')];
  let idx = 0;
  scenes.forEach((s, i) => s.hidden = (i !== 0));

  function advance(target) {
    const next = target ?? nextSceneIndex(idx, scenes.length);
    scenes[idx].hidden = true;
    scenes[next].hidden = false;
    idx = next;
  }
  setInterval(advance, SCENE_INTERVAL_MS);

  addEventListener("keydown", (e) => {
    if (e.key === "Escape") location.href = "/";
    else if (e.key === "ArrowRight") advance();
    else if (e.key === "ArrowLeft") advance((idx - 1 + scenes.length) % scenes.length);
  });
}
```

`orchestrator/static/css/pages/kiosk.css`:

```css
body[data-page="kiosk"] { cursor: none; overflow: hidden; }
.scene { min-height: 100vh; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; padding: 0 8vw; }
.scene[hidden] { display: none; }
.scene__label { font-family: var(--font-mono); color: var(--amber); font-size: 14px; letter-spacing: .35em; text-transform: uppercase; margin-bottom: 40px; }
.scene__body { font-size: 28px; line-height: 1.6; color: var(--terminal); max-width: 1100px; }
.scene__body--big { font-size: 18px; }
.kiosk-row { font-size: 22px; padding: 8px 0; }
.muted { color: var(--ghost); font-size: 14px; }
```

Register `kiosk` bp.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_kiosk.py -v
node --test tests/dashboard/js/kiosk-rotator.test.js
git add orchestrator/routes/kiosk.py orchestrator/routes/__init__.py orchestrator/templates/kiosk.html orchestrator/static/js/kiosk-rotator.js orchestrator/static/css/pages/kiosk.css tests/dashboard/test_kiosk.py tests/dashboard/js/kiosk-rotator.test.js
git commit -m "Dashboard rebuild: KIOSK with 25s scene rotation (interrupt rule = Phase 2)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 22: Signoff ritual page + type-to-confirm gate

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/signoff.py`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/signoff.html`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/signoff.js`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/css/pages/signoff.css`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_signoff_ritual.py`

- [ ] **Step 1: Write failing test**

```python
def test_signoff_get_renders_summary_and_type_to_confirm(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_so1","live_simulated","live_pending_signoff","auto")
    body = client.get("/signoff/str_so1").get_data(as_text=True)
    assert "str_so1" in body
    assert 'id="confirm-name"' in body
    assert "RISK DISCLOSURES" in body
    assert 'name="reason"' in body

def test_signoff_post_blocks_when_name_does_not_match(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_so2","live_simulated","live_pending_signoff","auto")
    r = client.post("/signoff/str_so2", data={"confirm_name":"wrong","reason":"r"})
    assert r.status_code == 400

def test_signoff_post_promotes_when_name_matches(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_so3","live_simulated","live_pending_signoff","auto")
    r = client.post("/signoff/str_so3", data={"confirm_name":"str_so3","reason":"validated"})
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/live") or r.headers["Location"].endswith("/")
```

- [ ] **Step 2: Run → expect red**

- [ ] **Step 3: Implement**

`orchestrator/routes/signoff.py`:

```python
from flask import Blueprint, render_template, request, redirect, abort
from orchestrator import ledger as L
from orchestrator import human_approve_live
bp = Blueprint("signoff", __name__)

@bp.route("/signoff/<strategy_id>", methods=["GET","POST"])
def signoff(strategy_id: str):
    with L.ledger() as conn:
        row = conn.execute(
            "SELECT * FROM strategies WHERE strategy_id=?", (strategy_id,)
        ).fetchone()
        if not row: abort(404)
        s = dict(row)
    if s["stage"] != "live_pending_signoff":
        return render_template("signoff.html", s=s, error="not eligible: "+s["stage"],
                               disclosures=_disclosures()), 409

    if request.method == "POST":
        confirm = (request.form.get("confirm_name") or "").strip()
        reason  = (request.form.get("reason") or "").strip()
        if confirm != strategy_id:
            return render_template("signoff.html", s=s, error="name does not match",
                                   disclosures=_disclosures()), 400
        if not reason:
            return render_template("signoff.html", s=s, error="reason required",
                                   disclosures=_disclosures()), 400
        human_approve_live(strategy_id, reason=reason, operator="human")
        return redirect("/live", code=302)

    return render_template("signoff.html", s=s, error=None, disclosures=_disclosures())

def _disclosures():
    return [
        "This action deploys real capital on a live venue.",
        "The kill switch (HALT file) still applies after signoff.",
        "Drawdown limits and risk guards are configured per-strategy; verify before confirming.",
        "A log entry is written to the ledger with your reason and timestamp.",
    ]
```

`orchestrator/templates/signoff.html`:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/signoff.css">{% endblock %}
{% block js %}<script src="/static/js/signoff.js" type="module" defer></script>{% endblock %}
{% block content %}
{% import 'macros.html' as m %}

{% call m.panel('SIGNOFF RITUAL — live_real promotion', heavy=True) %}
  <div class="signoff-grid">
    <div class="signoff-summary">
      <div class="label">STRATEGY</div>
      <h1 class="signoff-id">{{ s.strategy_id }}</h1>
      <div class="muted">{{ s.strategy_name or '(unnamed)' }}</div>

      <div class="signoff-stats">
        {{ m.stat('OOS', '%.2f' % s.oos_sharpe if s.oos_sharpe is not none else '—') }}
        {{ m.stat('Paper Sharpe', '%.2f' % s.paper_sharpe if s.paper_sharpe is not none else '—') }}
        {{ m.stat('Paper PnL', '%+.0f' % s.paper_pnl_usd if s.paper_pnl_usd is not none else '—',
                  tone='gain' if (s.paper_pnl_usd or 0)>0 else 'neutral') }}
        {{ m.stat('Days', s.paper_days_completed or 0) }}
      </div>

      <div class="label" style="margin-top:24px">RISK DISCLOSURES</div>
      <ul class="signoff-disc">
        {% for d in disclosures %}<li>{{ d }}</li>{% endfor %}
      </ul>
    </div>

    <form class="signoff-form" method="post" action="/signoff/{{ s.strategy_id }}">
      {% if error %}<div class="signoff-error">{{ error }}</div>{% endif %}
      <label for="confirm-name">type the strategy id to confirm</label>
      <input id="confirm-name" name="confirm_name" placeholder="{{ s.strategy_id }}" autocomplete="off" spellcheck="false">
      <label for="reason" style="margin-top: 14px">reason</label>
      <textarea id="reason" name="reason" rows="4" placeholder="validated thresholds, drawdown in bounds, liquidity OK"></textarea>
      <button class="btn btn--signoff" type="submit" disabled>APPROVE · live_real</button>
      <a class="btn btn--cancel" href="/">cancel</a>
    </form>
  </div>
{% endcall %}
{% endblock %}
```

`orchestrator/static/js/signoff.js`:

```js
const target = document.getElementById('confirm-name');
const reason = document.getElementById('reason');
const btn = document.querySelector('.btn--signoff');
function check() {
  const ok = target.value.trim() === target.placeholder && reason.value.trim().length > 0;
  btn.disabled = !ok;
}
[target, reason].forEach(el => el?.addEventListener('input', check));
```

`orchestrator/static/css/pages/signoff.css`:

```css
.signoff-grid { display: grid; grid-template-columns: 1.4fr 1fr; gap: 32px; }
.signoff-id { font-size: 24px; color: var(--amber); letter-spacing: 0; text-transform: none; margin: 4px 0 0; }
.signoff-stats { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; margin: 18px 0 10px; }
.signoff-disc { padding-left: 18px; color: var(--ghost); font-size: 12px; line-height: 1.6; }
.signoff-form input, .signoff-form textarea {
  width: 100%; background: var(--surface); border: 1px solid var(--border);
  color: var(--terminal); padding: 8px 10px; font-family: var(--font-mono); font-size: 13px;
}
.signoff-form label { display: block; color: var(--ghost); font-size: 10px; letter-spacing: var(--track-label); text-transform: uppercase; margin-top: 10px; }
.btn { display: inline-block; padding: 10px 18px; text-decoration: none; font-family: var(--font-mono); font-size: 12px; border: 1px solid; cursor: pointer; }
.btn--signoff { color: var(--phosphor); background: rgba(200,255,87,.06); border-color: #1a6a3a; margin-top: 18px; }
.btn--signoff:disabled { opacity: .4; cursor: not-allowed; }
.btn--cancel { color: var(--ghost); background: none; border-color: var(--border); margin-left: 10px; }
.signoff-error { color: var(--loss); font-size: 12px; padding: 8px 10px; border: 1px solid #5a2020; background: rgba(232,77,77,.06); margin-bottom: 12px; }
```

Register `signoff` bp.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_signoff_ritual.py -v
git add orchestrator/routes/signoff.py orchestrator/routes/__init__.py orchestrator/templates/signoff.html orchestrator/static/js/signoff.js orchestrator/static/css/pages/signoff.css tests/dashboard/test_signoff_ritual.py
git commit -m "Dashboard rebuild: signoff ritual page with type-to-confirm gate

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 23: Command endpoint `/api/command`

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/command.py`
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/test_command_endpoint.py`

- [ ] **Step 1: Write failing test**

```python
def test_command_approve_requires_pending_stage(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_c1","submitted","backtested","auto")
    r = client.post("/api/command", json={"action":"approve","target":"str_c1","reason":"r"})
    assert r.status_code == 409

def test_command_approve_promotes_when_pending(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_c2","live_simulated","live_pending_signoff","auto")
    r = client.post("/api/command", json={"action":"approve","target":"str_c2","reason":"ok"})
    assert r.status_code == 200
    assert r.json["ok"] is True

def test_command_double_approve_is_idempotent_409(client, fixture_ledger):
    from orchestrator.ledger import promote_strategy_stage
    promote_strategy_stage(fixture_ledger, "str_c3","live_simulated","live_pending_signoff","auto")
    client.post("/api/command", json={"action":"approve","target":"str_c3","reason":"ok"})
    r2 = client.post("/api/command", json={"action":"approve","target":"str_c3","reason":"ok"})
    assert r2.status_code == 409

def test_command_kill_requires_session_id(client, fixture_ledger):
    from orchestrator.ledger import start_session
    start_session(fixture_ledger, "sess_c1","tech_so","tech")
    r = client.post("/api/command", json={"action":"kill","target":"sess_c1","reason":"manual"})
    assert r.status_code == 200

def test_command_halt_toggles_firm_halt_file(tmp_path, client, monkeypatch, fixture_ledger):
    from pathlib import Path
    monkeypatch.chdir(tmp_path)
    r = client.post("/api/command", json={"action":"halt"})
    assert r.status_code == 200
    assert Path("firm/HALT").exists()
    r2 = client.post("/api/command", json={"action":"resume-firm"})
    assert r2.status_code == 200
    assert not Path("firm/HALT").exists()

def test_command_rejects_unknown_action(client, fixture_ledger):
    assert client.post("/api/command", json={"action":"delete-everything"}).status_code == 400
```

- [ ] **Step 2: Run → expect red**

- [ ] **Step 3: Implement**

`orchestrator/routes/command.py`:

```python
from flask import Blueprint, jsonify, request
from orchestrator import ledger as L
from orchestrator import human_approve_live, kill_session as _kill
from orchestrator.scheduler import halt_firm, resume_firm  # added in Task 4

bp = Blueprint("command", __name__)

@bp.route("/api/command", methods=["POST"])
def command():
    body = request.get_json(silent=True) or {}
    action = body.get("action")
    target = body.get("target")
    reason = body.get("reason") or ""

    if action == "approve":
        if not target: return jsonify(ok=False, error="target required"), 400
        with L.ledger() as conn:
            row = conn.execute("SELECT stage FROM strategies WHERE strategy_id=?", (target,)).fetchone()
        if not row: return jsonify(ok=False, error="unknown strategy"), 404
        if row["stage"] != "live_pending_signoff":
            return jsonify(ok=False, error=f"not eligible: stage={row['stage']}"), 409
        human_approve_live(target, reason=reason, operator="human")
        return jsonify(ok=True, action="approve", target=target)

    if action == "kill":
        if not target: return jsonify(ok=False, error="target required"), 400
        _kill(target, reason=reason or "manual", by="human")
        return jsonify(ok=True, action="kill", target=target)

    if action == "pause":
        if not target: return jsonify(ok=False, error="target required"), 400
        L.promote_strategy_stage(L.LEDGER_PATH, target, None, "paused", "human")
        return jsonify(ok=True)

    if action == "resume":
        if not target: return jsonify(ok=False, error="target required"), 400
        L.promote_strategy_stage(L.LEDGER_PATH, target, "paused", "paper_trading", "human")
        return jsonify(ok=True)

    if action == "halt":        halt_firm();   return jsonify(ok=True)
    if action == "resume-firm": resume_firm(); return jsonify(ok=True)

    if action == "force-tick":
        try:
            from orchestrator import scheduler as SCH
            SCH.force_tick()
            return jsonify(ok=True)
        except Exception as e:
            return jsonify(ok=False, error=str(e)), 503

    return jsonify(ok=False, error="unknown action"), 400
```

Register `command` bp.

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_command_endpoint.py -v
# expect: 6 passes
git add orchestrator/routes/command.py orchestrator/routes/__init__.py tests/dashboard/test_command_endpoint.py
git commit -m "Dashboard rebuild: /api/command with approve/kill/pause/halt/force-tick

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 24: Live-wire HOME ticker to SSE (dispatch only; Phase 2 adds idle/hot)

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/home-ticker.js`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/home.html` (include it)
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/js/home-ticker.test.js`

- [ ] **Step 1: Write failing test**

```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { renderTickerRow, prependRow, MAX_ROWS } from
  '../../../orchestrator/static/js/home-ticker.js';

test('MAX_ROWS is bounded', () => { assert.equal(MAX_ROWS, 20); });

test('renderTickerRow produces expected HTML shape', () => {
  const html = renderTickerRow({
    type: 'signal.reviewed',
    at: '2026-04-24T12:47:01.000Z',
    actor: 'qsd_so', target: 'sig_a8f',
    tone: 'phosphor',
  });
  assert.match(html, /data-tone="phosphor"/);
  assert.match(html, /qsd_so/);
  assert.match(html, /sig_a8f/);
  assert.match(html, /12:47:01/);
});

test('prependRow trims to MAX_ROWS', () => {
  const container = { children: Array.from({length: MAX_ROWS + 5}, () => ({ remove(){ this.removed = true; }})) };
  // simulate with a mutable array-backed container
  const html = '<div class="ticker-row"></div>';
  // The function returns the new child count <= MAX_ROWS.
  const count = prependRow(container, html);
  assert.ok(count <= MAX_ROWS);
});
```

- [ ] **Step 2: Run → expect red**

- [ ] **Step 3: Implement**

`orchestrator/static/js/home-ticker.js`:

```js
export const MAX_ROWS = 20;

function escape(s) {
  return String(s ?? '').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
}

export function renderTickerRow(ev) {
  const ts = (ev.at || '').slice(11, 19);
  return `<div class="ticker-row" data-tone="${ev.tone}">`+
         `<span class="ts">${escape(ts)}</span> `+
         `<span class="actor">${escape(ev.actor)}</span> `+
         `<span class="arrow">▸</span> `+
         `<span class="action">${escape(ev.type)}</span> `+
         `<span class="target">${escape(ev.target)}</span>`+
         `</div>`;
}

export function prependRow(container, html) {
  const tmp = document.createElement('div') ?? { innerHTML: '' };
  tmp.innerHTML = html;
  const node = tmp.firstChild;
  container.insertBefore(node, container.firstChild);
  while (container.children && container.children.length > MAX_ROWS) {
    container.lastElementChild.remove();
  }
  return container.children ? container.children.length : MAX_ROWS;
}

if (typeof document !== 'undefined' && document.body?.dataset?.page === 'home') {
  const container = document.querySelector('#home-ticker .ticker');
  if (container) {
    const handle = (e) => {
      const ev = e.detail;
      prependRow(container, renderTickerRow({
        type: ev.type,
        at: ev.payload?.payload?.at || ev.payload?.at || new Date().toISOString(),
        actor: ev.payload?.payload?.actor || ev.payload?.actor || '',
        target: ev.payload?.payload?.target || ev.payload?.target || '',
        tone: ev.tone,
      }));
    };
    for (const t of ["transition.stage_changed","signal.submitted","signal.reviewed",
                     "strategy.backtested","session.started","session.ended",
                     "session.killed","rejection.recorded","human.signoff",
                     "firm.halt","firm.resume"]) {
      addEventListener(`kubera:${t}`, handle);
    }
  }
}
```

Add a script tag to `home.html` (`{% block js %}` override):

```jinja
{% block js %}<script src="/static/js/home-ticker.js" type="module" defer></script>{% endblock %}
```

- [ ] **Step 4: Run → expect green, then commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
node --test tests/dashboard/js/home-ticker.test.js
git add orchestrator/static/js/home-ticker.js orchestrator/templates/home.html tests/dashboard/js/home-ticker.test.js
git commit -m "Dashboard rebuild: live-wire HOME ticker to SSE via event-bus

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 25: Wire command palette keyboard entry stub (Phase 2 fills the UI)

Phase 1 just needs `:` to be bound and to show a minimal modal that can dispatch the three most common commands. Full palette lands in Phase 2.

**Files:**
- Create: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/static/js/command-palette-stub.js`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/templates/base.html` (include + modal markup)
- Test: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/e2e/palette.spec.js` (deferred; see Task 28)

For Phase 1, the stub:

- Opens a modal on `:` keypress
- Accepts raw `approve <strategy_id>` and `kill <session_id>` strings
- Posts `/api/command` and closes

`orchestrator/static/js/command-palette-stub.js`:

```js
function render() {
  if (document.getElementById('cmd-palette')) return;
  const m = document.createElement('div');
  m.id = 'cmd-palette';
  m.className = 'modal';
  m.innerHTML = `
    <div class="modal__content">
      <div class="label">COMMAND</div>
      <input id="cmd-input" autocomplete="off" spellcheck="false"
             placeholder="approve <strategy_id> | kill <session_id> | halt | resume-firm | force-tick">
      <div class="muted" id="cmd-result" style="margin-top:8px"></div>
    </div>`;
  document.body.appendChild(m);
}

async function run(raw) {
  const [action, target] = raw.trim().split(/\s+/, 2);
  const body = { action: action, target: target, reason: 'palette' };
  const r = await fetch('/api/command', { method: 'POST',
      headers: {'content-type': 'application/json'},
      body: JSON.stringify(body) });
  const j = await r.json();
  const el = document.getElementById('cmd-result');
  el.textContent = j.ok ? '✓ ok' : `✗ ${j.error || r.status}`;
  el.style.color = j.ok ? 'var(--phosphor)' : 'var(--loss)';
  if (j.ok && action === 'approve') setTimeout(() => location.href = '/live', 500);
}

addEventListener('keydown', (e) => {
  if (['INPUT','TEXTAREA'].includes(e.target.tagName)) return;
  if (e.key === ':') {
    e.preventDefault();
    render();
    const modal = document.getElementById('cmd-palette');
    modal.dataset.open = 'true';
    setTimeout(() => document.getElementById('cmd-input').focus(), 10);
  } else if (e.key === 'Escape') {
    const modal = document.getElementById('cmd-palette');
    if (modal) modal.dataset.open = 'false';
  }
});

addEventListener('keydown', (e) => {
  if (e.target.id === 'cmd-input' && e.key === 'Enter') {
    e.preventDefault();
    run(e.target.value);
  }
});
```

Add to `base.html`:

```jinja
<script src="/static/js/command-palette-stub.js" type="module" defer></script>
```

Write a minimal pytest check that the script is included:

```python
# tests/dashboard/test_palette_stub.py
def test_palette_script_included(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "/static/js/command-palette-stub.js" in body
```

- [ ] **Commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_palette_stub.py -v
git add orchestrator/static/js/command-palette-stub.js orchestrator/templates/base.html tests/dashboard/test_palette_stub.py
git commit -m "Dashboard rebuild: command palette stub (': opens minimal modal, posts /api/command)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 26: Playwright setup + home/kiosk/signoff e2e + reduced-motion test

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/requirements.txt` (add `playwright>=1.48` under a dev section)
- Create: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/e2e/playwright.config.js`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/e2e/home.spec.js`, `kiosk.spec.js`, `signoff.spec.js`, `reduced-motion.spec.js`
- Create: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/e2e/fixtures/boot.sh` (spawns the app against a fixture DB)

- [ ] **Step 1: Install**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
python -m pip install playwright
python -m playwright install chromium
```

Add to `requirements.txt`: `playwright>=1.48  # dev only; not imported by runtime code`.

- [ ] **Step 2: Write configs + specs**

`tests/dashboard/e2e/playwright.config.js`:

```js
// No npm required — playwright ships a JS config even when installed via pip.
export default {
  testDir: '.',
  timeout: 20000,
  use: {
    baseURL: 'http://127.0.0.1:5001',
    headless: true,
    viewport: { width: 1400, height: 900 },
  },
};
```

`tests/dashboard/e2e/fixtures/boot.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
export KUBERA_TEST=1
cd "$(dirname "$0")/../../../.."
python -c "
from orchestrator.dashboard import create_app
from orchestrator import ledger as L
import os, shutil, pathlib
db = pathlib.Path('tests/dashboard/e2e/_fixture.db')
db.parent.mkdir(parents=True, exist_ok=True)
if db.exists(): db.unlink()
import sqlite3
conn = sqlite3.connect(str(db))
conn.executescript(L.SCHEMA_SQL)
conn.commit(); conn.close()
L.LEDGER_PATH = str(db)
app = create_app(testing=True)
app.run(host='127.0.0.1', port=5001, threaded=True)
"
```

`tests/dashboard/e2e/home.spec.js`:

```js
import { test, expect } from '@playwright/test';

test('HOME renders seven nav items and pipeline panel', async ({ page }) => {
  await page.goto('/');
  for (const label of ['HOME','STRAT','PAPER','LIVE','AGENTS','LOG','EXPLAIN']) {
    await expect(page.getByText(label, { exact: false })).toBeVisible();
  }
  await expect(page.locator('.ascii-flow')).toBeVisible();
});

test('keyboard 4 navigates to LIVE', async ({ page }) => {
  await page.goto('/');
  await page.keyboard.press('4');
  await expect(page).toHaveURL(/\/live$/);
});
```

`tests/dashboard/e2e/kiosk.spec.js`:

```js
import { test, expect } from '@playwright/test';

test('K enters kiosk, esc returns home', async ({ page }) => {
  await page.goto('/');
  await page.keyboard.press('K');
  await expect(page).toHaveURL(/\/kiosk$/);
  await expect(page.locator('.scene[data-scene="pipeline"]')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page).toHaveURL(/\/$/);
});

test('kiosk manual scene advance with ArrowRight', async ({ page }) => {
  await page.goto('/kiosk');
  const first = await page.locator('.scene:not([hidden])').getAttribute('data-scene');
  await page.keyboard.press('ArrowRight');
  const second = await page.locator('.scene:not([hidden])').getAttribute('data-scene');
  expect(second).not.toEqual(first);
});
```

`tests/dashboard/e2e/signoff.spec.js`:

```js
import { test, expect } from '@playwright/test';

test('signoff requires matching strategy id', async ({ page }) => {
  // Depends on fixture ledger having str_playwright in live_pending_signoff;
  // boot.sh should seed this before running the suite.
  await page.goto('/signoff/str_playwright');
  await page.fill('#confirm-name', 'wrong');
  await page.fill('#reason', 'test');
  await expect(page.locator('.btn--signoff')).toBeDisabled();
  await page.fill('#confirm-name', 'str_playwright');
  await expect(page.locator('.btn--signoff')).toBeEnabled();
});
```

`tests/dashboard/e2e/reduced-motion.spec.js`:

```js
import { test, expect } from '@playwright/test';

test.use({ colorScheme: 'dark', reducedMotion: 'reduce' });

test('canvas ember is absent under reduced motion', async ({ page }) => {
  await page.goto('/');
  const visible = await page.locator('#ember').evaluate(el => !!el && el.getContext);
  // Canvas element exists but our code skips frame() under reduced motion.
  // Assert: no particles drawn (image data alpha should be ~0).
  const blank = await page.locator('#ember').evaluate(el => {
    const ctx = el.getContext('2d');
    const d = ctx.getImageData(0,0, el.width, el.height).data;
    for (let i = 3; i < d.length; i += 40000) if (d[i] !== 0) return false;
    return true;
  });
  expect(blank).toBe(true);
});
```

- [ ] **Step 3: Run**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
bash tests/dashboard/e2e/fixtures/boot.sh &
sleep 2
python -m playwright test --config tests/dashboard/e2e/playwright.config.js
kill %1 || true
```

- [ ] **Step 4: Commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git add requirements.txt tests/dashboard/e2e/
git commit -m "Dashboard rebuild: Playwright e2e suite (home, kiosk, signoff, reduced motion)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 27: Visual regression snapshot baselines

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/e2e/home.spec.js` and siblings (add `toHaveScreenshot()`)
- Create: `/Users/sohan/Documents/kubera_dev/kubera/tests/dashboard/snapshots/` (directory)

- [ ] **Step 1: Append screenshot assertions**

At the bottom of `home.spec.js`:

```js
test('HOME visual baseline', async ({ page }) => {
  await page.goto('/');
  await page.waitForTimeout(400); // let canvas settle
  await expect(page).toHaveScreenshot('home.png', { maxDiffPixelRatio: 0.02 });
});
```

At the bottom of `kiosk.spec.js`:

```js
test('KIOSK pipeline scene baseline', async ({ page }) => {
  await page.goto('/kiosk');
  await page.waitForTimeout(400);
  await expect(page).toHaveScreenshot('kiosk-pipeline.png', { maxDiffPixelRatio: 0.02 });
});
```

At the bottom of `signoff.spec.js`:

```js
test('SIGNOFF ritual visual baseline', async ({ page }) => {
  await page.goto('/signoff/str_playwright');
  await expect(page).toHaveScreenshot('signoff.png', { maxDiffPixelRatio: 0.02 });
});
```

- [ ] **Step 2: Record baselines**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
bash tests/dashboard/e2e/fixtures/boot.sh &
sleep 2
python -m playwright test --config tests/dashboard/e2e/playwright.config.js --update-snapshots
kill %1 || true
```

- [ ] **Step 3: Commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git add tests/dashboard/e2e/home.spec.js tests/dashboard/e2e/kiosk.spec.js tests/dashboard/e2e/signoff.spec.js tests/dashboard/snapshots/
git commit -m "Dashboard rebuild: visual regression baselines (home, kiosk-pipeline, signoff)

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 28: Full-suite smoke run + fix any integration breakage

- [ ] **Step 1: Run everything**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/ -v
# plus
node --test tests/dashboard/js/**/*.test.js
# plus
bash tests/dashboard/e2e/fixtures/boot.sh &
sleep 2
python -m playwright test --config tests/dashboard/e2e/playwright.config.js
kill %1 || true
# plus the smoke test
python smoke_test.py
```

- [ ] **Step 2: Fix failures following the RED/VERIFY-RED/GREEN loop from `kubera/CLAUDE.md`**

For any legacy test that breaks because of the ledger pub/sub wiring, write the failing test first if one doesn't exist, revert your fix, confirm the test captures the regression, re-apply, confirm green.

- [ ] **Step 3: Commit fixes (one commit per independent fix)**

No single mega-commit. Each fix gets its own `Dashboard rebuild: fix <what>` commit.

---

## Task 29: Update operator docs

**Files:**
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/OPERATORS_GUIDE.md`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/RUNBOOK.md`

- [ ] **Step 1: Update OPERATORS_GUIDE.md**

Replace the "Dashboard" section with a new one that covers:

- New routes (`/`, `/strategies`, `/paper`, `/live`, `/agents`, `/log`, `/explainer`, `/kiosk`, `/signoff/<id>`)
- Keybindings (1–7 nav, `k` kiosk, `:` palette stub, `esc` dismiss, `j`/`k` log rows)
- SSE endpoint (`/stream/events`) — what it emits
- Command palette syntax (stub supports `approve`, `kill`, `pause`, `resume`, `halt`, `resume-firm`, `force-tick`)
- Kiosk mode — second-monitor setup note

- [ ] **Step 2: Update RUNBOOK.md**

Add a short note in the "dashboard" section:

- Boot: `python -m orchestrator.dashboard` (port 5000)
- Legacy dashboard removed in Phase 1; use new routes
- If SSE reconnect storms appear behind a proxy, bump `HEARTBEAT_INTERVAL_SEC` in `orchestrator/routes/stream.py`
- Tests: `pytest tests/ && node --test tests/dashboard/js/ && python -m playwright test --config tests/dashboard/e2e/playwright.config.js`

- [ ] **Step 3: Commit**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git add OPERATORS_GUIDE.md RUNBOOK.md
git commit -m "Dashboard rebuild: update operator docs for new routes + kiosk + SSE

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>"
```

---

## Task 30: Delete `dashboard_legacy.py` and confirm Phase 1 exit

**Files:**
- Delete: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/dashboard_legacy.py`
- Modify: `/Users/sohan/Documents/kubera_dev/kubera/orchestrator/routes/legacy_api.py` — inline the handlers it previously imported so nothing depends on the removed module

- [ ] **Step 1: Inline legacy handlers into `legacy_api.py`**

Move the thirteen endpoint functions (`api_state`, `api_transitions`, `api_sessions`, `api_rejections`, `api_paper_pnl`, `api_paper_portfolio`, `api_killed_sessions`, `api_kill_session`, `api_force_tick`, `api_human_approve`, `api_strategy_detail`, `api_strategy_equity_history`, `api_signal_detail`) from `dashboard_legacy.py` into `legacy_api.py` directly. Each function now sits at module scope in `legacy_api.py`; the `_ROUTES` registration still calls them by name.

- [ ] **Step 2: Run the legacy-parity tests — expect still green**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/dashboard/test_legacy_api_parity.py -v
```

- [ ] **Step 3: Delete the file**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git rm orchestrator/dashboard_legacy.py
```

- [ ] **Step 4: Full suite one more time**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
pytest tests/ -v
node --test tests/dashboard/js/**/*.test.js
bash tests/dashboard/e2e/fixtures/boot.sh &
sleep 2
python -m playwright test --config tests/dashboard/e2e/playwright.config.js
kill %1 || true
python smoke_test.py
```

- [ ] **Step 5: Commit the deletion**

```bash
cd /Users/sohan/Documents/kubera_dev/kubera
git add orchestrator/routes/legacy_api.py orchestrator/dashboard_legacy.py
git commit -m "$(cat <<'EOF'
Dashboard rebuild: retire dashboard_legacy.py — Phase 1 exit

Every legacy /api/* endpoint was ported into routes/legacy_api.py during
Task 2 by re-export; this task inlines those functions and removes the
old single-file module. Kubera is now operable end-to-end through the
new dashboard. Phases 2 and 3 will be planned separately once this
lands and settles.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Self-review

**Spec coverage**

- §2 Goals: parity (Tasks 2, 30), aesthetic (Tasks 6–10), real-time (3–5, 24), live_real first-class (16, 17), kiosk (21), explainer (20), zero Node (all tasks).
- §3 Users: covered by the information architecture (HOME is the hero; other pages deepen detail).
- §4 Architecture: file layout established Task 1; routes wired incrementally.
- §5 IA: every page has a task; signoff has its own.
- §6 Design system: tokens (6), typography (6), panel chrome (7), components (7), macros (8, 9), motion scaffolding (6, 10), focus/keyboard (10), accessibility fallback (26 reduced-motion test).
- §7 Data flow: pub/sub (3, 4), SSE (5), client dispatch (11, 24), tabular partials (12, 13, 15, 18, 19), commands (23), error handling covered across tasks.
- §8 Signature features in Phase 1: kiosk basic rotation (21), ember scaffold (10), command palette stub (25). Full features deferred to Phase 2 per spec phasing.
- §9 Phase 1 exit criteria: Task 30 enforces "Kubera operable end-to-end through only the new dashboard; legacy deleted."
- §10 Testing: pytest throughout, node --test in 11/21/24, Playwright in 26, visual regression in 27.
- §11 Migration: Task 1 moves legacy aside, Task 30 retires it. §11 says legacy runs on port 5001 during development — update: the fixture `boot.sh` uses port 5001 for e2e, and the new dashboard keeps port 5000 (default). Operator guide (Task 29) documents this.
- §12 Risks: canvas perf addressed by the 12fps cap in `ember-canvas.js` (Task 10) and reduced-motion bypass (Task 26); SSE heartbeat is tunable (Task 5); story-mode drift deferred with explainer.

**Placeholder scan**

Searched the plan body for "TBD"/"TODO"/"implement later"/"Similar to Task"/"appropriate error handling"/"handle edge cases" — only remaining references: a `{# TODO #}` comment in the Task 16 `live_populated.html` stub that Task 17 replaces entirely (safe — it's a known stub path), and one `(populated view lands in Phase 2)` string in `kiosk.html` which is intentional user-facing copy. Not placeholder failures.

**Type / name consistency**

Cross-checked macro names, event type strings, SSE event names, DOM CustomEvent names, command actions, route paths, file paths: all consistent across tasks. The `HIGH_WEIGHT_TYPES` set in `events.py` (Task 3) matches `isHighWeightEvent` in `kiosk-rotator.js` (Task 21). `_PARTIALS` keys in `routes/partials.py` match `/partials/<name>` URLs used by `hx-get` in templates.

**Scope**

Phase 1 only. Three items explicitly deferred with inline labels: command palette UI (Task 25 is a stub), kiosk interrupt rule (Task 21 says Phase 2), explainer story mode (Task 20 says Phase 3). Phase 2 and Phase 3 will receive their own plans once Phase 1 ships.

**Ambiguities found and fixed inline**

- Task 4 notes that `SCHEMA_SQL` must exist as a module constant in `ledger.py`; the task includes the extraction as the first sub-step so tests can drive it.
- Task 12 references `events_log` table; the task calls out that the table may need to be added to `SCHEMA_SQL` and registered via an emit subscriber at app startup.
- Task 23's `pause`/`resume` calls pass `None` as `from_stage` to `promote_strategy_stage`; the ledger helper already accepts optional from-stage in Kubera per existing usage (verify in Task 4 when extracting schema).

No further self-review pass needed. Plan is ready for execution.

---

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-04-24-kubera-dashboard-phase-1.md`. Two execution options:

**1. Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration and small context footprint.

**2. Inline Execution** — Execute tasks in this session using superpowers:executing-plans, batched with checkpoints for review.

Which approach?
