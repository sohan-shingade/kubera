# Home Redesign — Cockpit + Pipeline Spine — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the 11-panel stacked `/` page with an 8-zone hero-first cockpit layout that telegraphs "the firm acting" as the headline. Spec: `docs/superpowers/specs/2026-04-26-home-redesign-cockpit.md`.

**Architecture:** Each new zone is an htmx-polled fragment served by a new blueprint `orchestrator/routes/cockpit.py`. Pure-logic helpers (cycle-state derivation, token cost summary) live alongside the routes for unit testability. The home template (`orchestrator/templates/home.html`) is rewritten to include the new zones in fixed order. Existing partials in `orchestrator/routes/partials.py` and `orchestrator/templates/partials/` are reused where possible (`_audit_recent`, `_recent_rejections`, `_flint_paper_state`, `_pipeline_counts`); retired panel templates are deleted in the final task.

**Tech Stack:** Flask blueprints, Jinja templates, htmx polling + `flint-ws-poke` events, existing Theme A (phosphor palette) / B (ASCII chrome) / C (CRT artifacts) CSS. SQLite ledger reads via `orchestrator.ledger.ledger()` context manager. No new Python deps.

---

## File Structure

**Created:**
- `orchestrator/routes/cockpit.py` — new blueprint with helpers + zone routes (~350 LOC)
- `orchestrator/templates/partials/cockpit/hero.html`
- `orchestrator/templates/partials/cockpit/pipeline_spine.html`
- `orchestrator/templates/partials/cockpit/now_playing.html`
- `orchestrator/templates/partials/cockpit/agents_live.html`
- `orchestrator/templates/partials/cockpit/trading_book.html`
- `orchestrator/templates/partials/cockpit/signals_all.html`
- `orchestrator/templates/partials/cockpit/strategies_all.html`
- `orchestrator/templates/partials/cockpit/recent_activity.html`
- `orchestrator/templates/partials/cockpit/rejections.html`
- `orchestrator/templates/partials/cockpit/cost_ledger.html`
- `orchestrator/static/js/cockpit-keybinds.js` — `f`/`h`/`s` keybindings + tick debounce
- `orchestrator/static/css/pages/cockpit.css` — new zone styling (panels inherit base CSS)
- `tests/dashboard/test_cockpit_*.py` — one file per task (12 files)

**Modified:**
- `orchestrator/dashboard.py` — register new `cockpit` blueprint
- `orchestrator/templates/home.html` — rewrite to embed cockpit zones (Task 12)
- `orchestrator/routes/home.py` — drop helpers no longer needed for `/`
- `orchestrator/routes/partials.py` — delete dead helpers in cleanup task

**Deleted (Task 12):**
- `orchestrator/templates/partials/agent_diagram.html` (kept on `/agents` only? no — it's still used there. KEEP, just remove from home.)
- Dead helpers `_agents_heartbeat`, `_agents_roster_compact`, `_sessions_in_flight`, `_ticker` in `partials.py` (only if no other route references them — verified per task)

---

## Notes for the implementer

- **Use the existing testing patterns** — every dashboard test imports `client` and `fixture_ledger` from `tests/dashboard/conftest.py`. Don't roll your own. The fixture monkeypatches `orchestrator.ledger.LEDGER_PATH` to a tmp DB.
- **Reach the ledger module via sys.modules** — `orchestrator/__init__.py` re-exports the function `ledger`, shadowing the submodule. Pattern in `partials.py`:
  ```python
  import importlib, sys
  importlib.import_module("orchestrator.ledger")
  L = sys.modules["orchestrator.ledger"]
  ```
- **Strategy-aware tests use `seed_test_parents`** from `orchestrator.ledger`. Signal-only seeds pass `signal_id=...` without `strategy_id`.
- **Use `datetime(...)` wrappers in SQLite time comparisons** — not lexical. See `_vitals()` for the canonical example after the 2026-04-26 fix.
- **Phosphor brightness, not hue, for state** — Theme A invariants are pinned in `tests/dashboard/test_phosphor_palette.py`. Don't reintroduce `#ff5f87`-style red/green for gain/loss.
- **Commit after each task** — keep the history granular for review.

---

## Task 1: Cockpit blueprint scaffold

**Files:**
- Create: `orchestrator/routes/cockpit.py`
- Create: `orchestrator/templates/partials/cockpit/.gitkeep`
- Modify: `orchestrator/dashboard.py` (register blueprint)
- Test: `tests/dashboard/test_cockpit_scaffold.py`

- [ ] **Step 1: Write the failing test**

Create `tests/dashboard/test_cockpit_scaffold.py`:

```python
"""Cockpit scaffold — blueprint registers + a sentinel zone route returns 200."""


def test_cockpit_blueprint_registered(app):
    rules = {r.rule for r in app.url_map.iter_rules()}
    assert "/partials/cockpit/_ping" in rules, \
        "cockpit blueprint not registered (or missing _ping sentinel route)"


def test_cockpit_ping_returns_pong(client):
    r = client.get("/partials/cockpit/_ping")
    assert r.status_code == 200
    assert r.get_data(as_text=True).strip() == "pong"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/dashboard/test_cockpit_scaffold.py -v`
Expected: both fail — blueprint doesn't exist.

- [ ] **Step 3: Create the blueprint module**

Create `orchestrator/routes/cockpit.py`:

```python
"""Cockpit zones — fragment-rendered partials for the redesigned home page.

Each zone is its own htmx-polled fragment. Pure-logic helpers (cycle state,
token cost) are kept in this module so they can be unit-tested without
hitting Flask. Spec: docs/superpowers/specs/2026-04-26-home-redesign-cockpit.md.
"""
from __future__ import annotations

import importlib
import sys

from flask import Blueprint

importlib.import_module("orchestrator.ledger")
L = sys.modules["orchestrator.ledger"]

bp = Blueprint("cockpit", __name__)


@bp.route("/partials/cockpit/_ping")
def _ping():
    return "pong"
```

- [ ] **Step 4: Register the blueprint**

In `orchestrator/dashboard.py`, find where existing blueprints are registered and add the cockpit registration. Look for the line registering `partials.bp`. Add immediately after:

```python
    from orchestrator.routes import cockpit
    app.register_blueprint(cockpit.bp)
```

- [ ] **Step 5: Create the cockpit partials directory marker**

Run: `touch orchestrator/templates/partials/cockpit/.gitkeep`

- [ ] **Step 6: Run test to verify it passes**

Run: `python -m pytest tests/dashboard/test_cockpit_scaffold.py -v`
Expected: 2 passed.

- [ ] **Step 7: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/dashboard.py \
        orchestrator/templates/partials/cockpit/.gitkeep \
        tests/dashboard/test_cockpit_scaffold.py
git commit -m "Cockpit redesign: scaffold blueprint + sentinel _ping route"
```

---

## Task 2: Cycle-state derivation helper

**Files:**
- Modify: `orchestrator/routes/cockpit.py` (add `derive_cycle_state` function)
- Test: `tests/dashboard/test_cockpit_cycle_state.py`

The cycle-state derivation reads the ledger + the `firm/HALT` file and returns one of seven states. Precedence (top wins): `HALTED` > `AWAITING SIGNOFF` > `RESEARCHING` > `REVIEWING` > `IMPLEMENTING` > `TRADING` > `IDLE`.

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_cycle_state.py`:

```python
"""Cycle-state derivation — precedence + per-state coverage."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from orchestrator.routes.cockpit import derive_cycle_state


def _seed_session(ledger_path, role: str, agent_id: str = "researcher_so",
                   ended: bool = False, started_minutes_ago: int = 0):
    """Insert one sessions row with controllable end-state."""
    from datetime import datetime, timezone, timedelta
    ts = (datetime.now(timezone.utc) - timedelta(minutes=started_minutes_ago)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    end_ts = ts if ended else None
    con = sqlite3.connect(ledger_path)
    con.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES (?, ?, '2026-04-25T00:00:00Z', 1, 500000, 50)",
        (agent_id, role),
    )
    con.execute(
        "INSERT INTO sessions (role, prompt, started_at, ended_at, agent_id) "
        "VALUES (?, '-', ?, ?, ?)",
        (role, ts, end_ts, agent_id),
    )
    con.commit()
    con.close()


def test_idle_when_nothing_in_flight(fixture_ledger):
    assert derive_cycle_state(fixture_ledger) == "IDLE"


def test_researching_when_researcher_in_flight(fixture_ledger):
    _seed_session(fixture_ledger, role="researcher", ended=False)
    assert derive_cycle_state(fixture_ledger) == "RESEARCHING"


def test_reviewing_when_qsd_in_flight_no_researcher(fixture_ledger):
    _seed_session(fixture_ledger, role="qsd", agent_id="qsd_so", ended=False)
    assert derive_cycle_state(fixture_ledger) == "REVIEWING"


def test_implementing_when_tech_in_flight(fixture_ledger):
    _seed_session(fixture_ledger, role="tech", agent_id="tech_so", ended=False)
    assert derive_cycle_state(fixture_ledger) == "IMPLEMENTING"


def test_researcher_takes_precedence_over_qsd(fixture_ledger):
    _seed_session(fixture_ledger, role="qsd", agent_id="qsd_so", ended=False)
    _seed_session(fixture_ledger, role="researcher", agent_id="researcher_so",
                   ended=False)
    assert derive_cycle_state(fixture_ledger) == "RESEARCHING"


def test_pending_signoff_overrides_activity(fixture_ledger):
    _seed_session(fixture_ledger, role="researcher", ended=False)
    sqlite3.connect(fixture_ledger).execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) "
        "VALUES ('strat_pending', 'sig_seed', 'live_pending_signoff', "
        "        '2026-04-26T00:00:00Z', '/tmp/x.py')"
    ).connection.commit()
    # need parent signal too — seed_test_parents is in conftest fixture; here
    # we use the seeded one provided implicitly. If not, dummy-insert:
    sqlite3.connect(fixture_ledger).execute(
        "INSERT OR IGNORE INTO signals (signal_id, researcher_id, created_at, "
        "                                 asset_class, artifact_path, status) "
        "VALUES ('sig_seed', 'researcher_so', '2026-04-26T00:00:00Z', "
        "        'crypto_perps', '/tmp/s.json', 'approved')"
    ).connection.commit()
    assert derive_cycle_state(fixture_ledger) == "AWAITING SIGNOFF"


def test_halted_overrides_everything(fixture_ledger, tmp_path, monkeypatch):
    # HALT file is checked relative to FIRM_ROOT; dashboard reads from
    # FIRM_ROOT in partials.py. Patch the cockpit module's FIRM_ROOT.
    from orchestrator.routes import cockpit as C
    halt_dir = tmp_path / "firm"
    halt_dir.mkdir()
    (halt_dir / "HALT").write_text("")
    monkeypatch.setattr(C, "FIRM_ROOT", halt_dir, raising=False)
    _seed_session(fixture_ledger, role="researcher", ended=False)
    assert derive_cycle_state(fixture_ledger) == "HALTED"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/dashboard/test_cockpit_cycle_state.py -v`
Expected: ImportError for `derive_cycle_state` then AttributeError after fix attempts.

- [ ] **Step 3: Implement `derive_cycle_state` and `FIRM_ROOT`**

Append to `orchestrator/routes/cockpit.py`:

```python
from pathlib import Path

# Repo firm directory; tests monkeypatch this when needed.
FIRM_ROOT = Path(__file__).resolve().parent.parent.parent / "firm"


_ROLE_TO_STATE = {
    "researcher": "RESEARCHING",
    "qsd":        "REVIEWING",
    "reviewer":   "REVIEWING",
    "tech":       "IMPLEMENTING",
    "qt":         "IMPLEMENTING",
}

# Precedence order (highest first). Used to pick a single state when
# multiple roles have in-flight sessions simultaneously.
_STATE_ORDER = ["RESEARCHING", "REVIEWING", "IMPLEMENTING"]


def derive_cycle_state(ledger_path) -> str:
    """Return one of: HALTED, AWAITING SIGNOFF, RESEARCHING, REVIEWING,
    IMPLEMENTING, TRADING, IDLE.

    Precedence: HALTED > AWAITING SIGNOFF > role-derived activity > IDLE.
    """
    if (FIRM_ROOT / "HALT").exists():
        return "HALTED"

    import sqlite3
    con = sqlite3.connect(ledger_path)
    try:
        # Pending signoff overrides any activity below.
        n_pending = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_pending_signoff'"
        ).fetchone()[0]
        if n_pending > 0:
            return "AWAITING SIGNOFF"

        # In-flight sessions, by role.
        roles_in_flight = {
            r[0] for r in con.execute(
                "SELECT DISTINCT role FROM sessions WHERE ended_at IS NULL "
                "AND datetime(started_at) >= datetime('now','-1 hour')"
            ).fetchall()
        }
        states = {_ROLE_TO_STATE.get(r) for r in roles_in_flight}
        states.discard(None)
        for s in _STATE_ORDER:
            if s in states:
                return s

        # No agent in flight — but maybe trading.
        # TRADING: at least one paper strategy ticked recently. Use
        # `last_paper_poll_ts` (updated each tick on /paper) as a proxy.
        n_recent = con.execute(
            "SELECT COUNT(*) FROM strategies "
            "WHERE last_paper_poll_ts IS NOT NULL "
            "  AND datetime(last_paper_poll_ts) >= datetime('now','-2 minute')"
        ).fetchone()[0]
        if n_recent > 0:
            return "TRADING"

        return "IDLE"
    finally:
        con.close()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/dashboard/test_cockpit_cycle_state.py -v`
Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        tests/dashboard/test_cockpit_cycle_state.py
git commit -m "Cockpit redesign: derive_cycle_state with HALT/signoff/role precedence"
```

---

## Task 3: Token cost summary helper

**Files:**
- Modify: `orchestrator/routes/cockpit.py` (add `token_cost_summary`)
- Test: `tests/dashboard/test_cockpit_token_cost.py`

`token_cost_summary` aggregates `sessions.tokens_used` across three time windows + computes per-acceptance and per-promotion ratios. Cost rate is a tunable constant.

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_token_cost.py`:

```python
"""Token cost summary — windowed token counts + per-event cost ratios."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta

from orchestrator.routes.cockpit import token_cost_summary, TOKEN_COST_USD


def _seed_session_tokens(ledger_path, tokens: int, hours_ago: float):
    ts = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    con = sqlite3.connect(ledger_path)
    con.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50)"
    )
    con.execute(
        "INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        "VALUES ('researcher','-',?, 'researcher_so', ?)",
        (ts, tokens),
    )
    con.commit()
    con.close()


def test_today_window_sums_only_last_24h(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=10_000, hours_ago=2)
    _seed_session_tokens(fixture_ledger, tokens=99_000, hours_ago=48)
    s = token_cost_summary(fixture_ledger)
    assert s["today_tokens"] == 10_000


def test_week_window_sums_last_7d(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=10_000, hours_ago=2)
    _seed_session_tokens(fixture_ledger, tokens=20_000, hours_ago=24 * 5)
    _seed_session_tokens(fixture_ledger, tokens=99_000, hours_ago=24 * 10)
    s = token_cost_summary(fixture_ledger)
    assert s["week_tokens"] == 30_000


def test_inception_includes_all_rows(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=10_000, hours_ago=2)
    _seed_session_tokens(fixture_ledger, tokens=99_000, hours_ago=24 * 30)
    s = token_cost_summary(fixture_ledger)
    assert s["inception_tokens"] == 109_000


def test_cost_uses_constant_rate(fixture_ledger):
    _seed_session_tokens(fixture_ledger, tokens=1_000_000, hours_ago=1)
    s = token_cost_summary(fixture_ledger)
    expected = round(1_000_000 * TOKEN_COST_USD, 2)
    assert s["today_cost_usd"] == expected


def test_per_accepted_signal_ratio(fixture_ledger):
    """spend_per_accepted_signal = inception_tokens * rate / accepted_count."""
    _seed_session_tokens(fixture_ledger, tokens=1_000_000, hours_ago=2)
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a', 'researcher_so', '2026-04-26', 'crypto_perps', '/tmp/a.json', 'approved'),"
        "('sig_b', 'researcher_so', '2026-04-26', 'crypto_perps', '/tmp/b.json', 'approved'),"
        "('sig_c', 'researcher_so', '2026-04-26', 'crypto_perps', '/tmp/c.json', 'rejected');"
    )
    s = token_cost_summary(fixture_ledger)
    expected_ratio = round((1_000_000 * TOKEN_COST_USD) / 2, 2)  # 2 approved
    assert s["per_accepted_signal_usd"] == expected_ratio


def test_zero_acceptances_yields_none_for_ratio(fixture_ledger):
    """Avoid div-by-zero when no signals have been accepted yet."""
    _seed_session_tokens(fixture_ledger, tokens=1_000, hours_ago=1)
    s = token_cost_summary(fixture_ledger)
    assert s["per_accepted_signal_usd"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/dashboard/test_cockpit_token_cost.py -v`
Expected: ImportError for `token_cost_summary`.

- [ ] **Step 3: Implement `token_cost_summary`**

Append to `orchestrator/routes/cockpit.py`:

```python
# USD per token. Order-of-magnitude estimate (Sonnet 4.5 input/output
# blended). Tune in this single constant — every ratio downstream uses it.
TOKEN_COST_USD = 0.000003


def token_cost_summary(ledger_path) -> dict:
    """{today,week,inception}_{tokens,cost_usd} + per-accepted-signal +
    per-promoted-strat USD ratios."""
    import sqlite3
    con = sqlite3.connect(ledger_path)
    try:
        def sum_tokens(window_hours: int | None) -> int:
            if window_hours is None:
                row = con.execute(
                    "SELECT COALESCE(SUM(tokens_used),0) FROM sessions"
                ).fetchone()
            else:
                row = con.execute(
                    "SELECT COALESCE(SUM(tokens_used),0) FROM sessions "
                    "WHERE datetime(started_at) >= datetime('now', ?)",
                    (f"-{window_hours} hour",),
                ).fetchone()
            return int(row[0] or 0)

        today = sum_tokens(24)
        week = sum_tokens(24 * 7)
        inception = sum_tokens(None)
        n_approved = con.execute(
            "SELECT COUNT(*) FROM signals WHERE status='approved'"
        ).fetchone()[0]
        n_promoted = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage IN "
            "('paper_trading','live_simulated','live_pending_signoff','live_real')"
        ).fetchone()[0]

        def usd(t: int) -> float:
            return round(t * TOKEN_COST_USD, 2)

        per_acc = round((inception * TOKEN_COST_USD) / n_approved, 2) if n_approved else None
        per_prm = round((inception * TOKEN_COST_USD) / n_promoted, 2) if n_promoted else None

        return {
            "today_tokens": today,
            "today_cost_usd": usd(today),
            "week_tokens": week,
            "week_cost_usd": usd(week),
            "inception_tokens": inception,
            "inception_cost_usd": usd(inception),
            "per_accepted_signal_usd": per_acc,
            "per_promoted_strat_usd": per_prm,
        }
    finally:
        con.close()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/dashboard/test_cockpit_token_cost.py -v`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        tests/dashboard/test_cockpit_token_cost.py
git commit -m "Cockpit redesign: token_cost_summary helper with windowed totals + ratios"
```

---

## Task 4: Hero zone — partial route + template

**Files:**
- Modify: `orchestrator/routes/cockpit.py` (add `/partials/cockpit/hero` route + `_hero_context` helper)
- Create: `orchestrator/templates/partials/cockpit/hero.html`
- Test: `tests/dashboard/test_cockpit_hero.py`

The hero pulls cycle-state, paper book numbers (via `_flint_paper_state`), live capital, signals/24h count, strategies count, pending signoff count, and token cost summary into a single context dict, then renders the hero template.

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_hero.py`:

```python
"""Hero zone — content invariants."""
from __future__ import annotations

import sqlite3


def test_hero_route_returns_200(client):
    r = client.get("/partials/cockpit/hero")
    assert r.status_code == 200


def test_hero_shows_firm_autonomous_label(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "FIRM" in body
    assert "AUTONOMOUS" in body


def test_hero_shows_cycle_state(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "CYCLE" in body and "IDLE" in body


def test_hero_shows_paper_book_value(client, fixture_ledger, monkeypatch):
    """Hero pulls paper equity from the same _flint_paper_state used elsewhere."""
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: ({"active": 1, "equity": 90571.0, "pnl": 571.0,
                  "pnl_pct": 0.88, "_initial": 90000.0}, []),
    )
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "$90,571" in body
    assert "0.88" in body


def test_hero_shows_token_cost_today(client, fixture_ledger):
    from datetime import datetime, timezone, timedelta
    ts = (datetime.now(timezone.utc) - timedelta(hours=2)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        f"VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        f"VALUES ('researcher','-','{ts}','researcher_so',427000);"
    )
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    # 427,000 → 427K
    assert "427K" in body or "427,000" in body


def test_hero_shows_pending_signoff_count(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('strat_x','sig_x','live_pending_signoff','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "pending signoff" in body.lower()
    # Count "1" appears next to it
    assert ">1<" in body or " 1\n" in body or " 1 " in body


def test_hero_renders_live_capital_zero_as_idle(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert "live capital" in body.lower()
    # "— idle" or "— idle (POC)" — POC suffix is fine, just must be 'idle'
    assert "idle" in body.lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/dashboard/test_cockpit_hero.py -v`
Expected: 404 / template not found errors on first run.

- [ ] **Step 3: Implement the route + helper in `cockpit.py`**

Append to `orchestrator/routes/cockpit.py`:

```python
from flask import render_template


def _format_tokens(n: int) -> str:
    """427000 → '427K'; 1_500_000 → '1.5M'; small numbers shown raw."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{round(n / 1_000)}K"
    return str(n)


def _hero_context(ledger_path):
    """Bundle everything the hero template needs."""
    from orchestrator.routes.partials import _flint_paper_state
    import sqlite3
    from datetime import datetime, timezone

    portfolio, _ = _flint_paper_state()
    paper_equity = float(portfolio.get("equity", 0.0))
    paper_pnl_pct = float(portfolio.get("pnl_pct", 0.0))

    con = sqlite3.connect(ledger_path)
    try:
        n_signals_24h = con.execute(
            "SELECT COUNT(*) FROM signals "
            "WHERE datetime(created_at) >= datetime('now','-24 hour')"
        ).fetchone()[0]
        n_strategies = con.execute("SELECT COUNT(*) FROM strategies").fetchone()[0]
        n_pending = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_pending_signoff'"
        ).fetchone()[0]
        n_live_real = con.execute(
            "SELECT COUNT(*) FROM strategies WHERE stage='live_real'"
        ).fetchone()[0]
        live_equity = con.execute(
            "SELECT COALESCE(SUM(live_capital_usd),0) + COALESCE(SUM(live_pnl_usd),0) "
            "FROM strategies WHERE stage='live_real'"
        ).fetchone()[0] or 0.0
    finally:
        con.close()

    cost = token_cost_summary(ledger_path)
    cycle = derive_cycle_state(ledger_path)

    halted = cycle == "HALTED"
    pending_state = n_pending > 0

    return {
        "cycle": cycle,
        "now_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "paper_equity": paper_equity,
        "paper_pnl_pct": paper_pnl_pct,
        "live_equity": live_equity,
        "live_count": n_live_real,
        "tokens_24h_str": _format_tokens(int(cost["today_tokens"])),
        "cost_24h_usd": cost["today_cost_usd"],
        "n_signals_24h": n_signals_24h,
        "n_strategies": n_strategies,
        "n_pending": n_pending,
        "halted": halted,
        "pending_state": pending_state,
    }


@bp.route("/partials/cockpit/hero")
def hero_partial():
    ctx = _hero_context(L.LEDGER_PATH)
    return render_template("partials/cockpit/hero.html", **ctx)
```

- [ ] **Step 4: Create the hero template**

Create `orchestrator/templates/partials/cockpit/hero.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('FIRM ▸ AUTONOMOUS · CYCLE ▸ ' ~ cycle, heavy=True) %}
<div class="cockpit-hero">
  <div class="cockpit-hero__clock">{{ now_utc }}</div>

  <div class="cockpit-hero__grid">
    <div class="cockpit-hero__row">
      <span class="label">paper book</span>
      <span class="cockpit-hero__val" data-value>${{ '{:,.0f}'.format(paper_equity) }}</span>
      <span class="cockpit-hero__pct {{ 'num--pos' if paper_pnl_pct > 0 else ('num--neg' if paper_pnl_pct < 0 else '') }}">
        {{ '%+.2f' % paper_pnl_pct }}%
      </span>
    </div>

    <div class="cockpit-hero__row">
      <span class="label">live capital</span>
      {% if live_count > 0 %}
        <span class="cockpit-hero__val" data-value>${{ '{:,.0f}'.format(live_equity) }}</span>
        <span class="muted">· {{ live_count }} strat{{ 's' if live_count != 1 else '' }}</span>
      {% else %}
        <span class="muted">— idle (POC)</span>
      {% endif %}
    </div>

    <div class="cockpit-hero__row">
      <span class="label">tokens 24h</span>
      <span class="cockpit-hero__val" data-value>{{ tokens_24h_str }}</span>
      <span class="muted">· ${{ '%.2f' % cost_24h_usd }}</span>
    </div>

    <div class="cockpit-hero__row">
      <span class="label">signals 24h</span>
      <span class="cockpit-hero__val" data-value>{{ n_signals_24h }}</span>
    </div>

    <div class="cockpit-hero__row">
      <span class="label">strategies</span>
      <span class="cockpit-hero__val" data-value>{{ n_strategies }}</span>
    </div>

    <div class="cockpit-hero__row">
      <span class="label">pending signoff</span>
      <span class="cockpit-hero__val {{ 'num--pos' if pending_state else '' }}" data-value>{{ n_pending }}</span>
    </div>
  </div>

  <div class="cockpit-hero__buttons">
    <button class="cockpit-btn" id="btn-force-tick" {% if halted %}disabled{% endif %} data-key="f">[ FORCE TICK ]</button>
    <button class="cockpit-btn" id="btn-halt-toggle" data-key="h">{% if halted %}[ RESUME ]{% else %}[ HALT ]{% endif %}</button>
    {% if pending_state %}
      <a class="cockpit-btn cockpit-btn--pending" id="btn-signoff" href="/kiosk" data-key="s">[ SIGNOFF QUEUE → ]</a>
    {% endif %}
  </div>
</div>
{% endcall %}
```

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest tests/dashboard/test_cockpit_hero.py -v`
Expected: 7 passed.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/templates/partials/cockpit/hero.html \
        tests/dashboard/test_cockpit_hero.py
git commit -m "Cockpit redesign: hero zone (cycle/equity/cost/signoff buttons)"
```

---

## Task 5: Pipeline spine zone

**Files:**
- Modify: `orchestrator/routes/cockpit.py` (add `pipeline_counts_full` + `/partials/cockpit/pipeline_spine` route)
- Create: `orchestrator/templates/partials/cockpit/pipeline_spine.html`
- Test: `tests/dashboard/test_cockpit_pipeline_spine.py`

The spine visualizes 8 stages (3 signal-side, 5 strategy-side). Counts come from both tables.

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_pipeline_spine.py`:

```python
"""Pipeline spine zone — 8 stages with counts + last-action footer."""
from __future__ import annotations

import sqlite3


PIPELINE_STAGES = [
    "submit", "review", "approved",
    "backtested", "paper_trading", "live_simulated",
    "live_pending_signoff", "live_real",
]


def test_pipeline_spine_route_returns_200(client):
    r = client.get("/partials/cockpit/pipeline_spine")
    assert r.status_code == 200


def test_spine_renders_all_eight_stages(client, fixture_ledger):
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    for stage in PIPELINE_STAGES:
        # token may be uppercased in render
        assert stage.upper().replace("_", " ") in body.upper() \
            or stage.upper() in body.upper(), \
            f"spine missing stage {stage!r}"


def test_spine_counts_signal_side(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','submitted'),"
        "('sig_b','researcher_so','2026-04-26','crypto_perps','/tmp/b.json','submitted'),"
        "('sig_c','researcher_so','2026-04-26','crypto_perps','/tmp/c.json','under_review'),"
        "('sig_d','researcher_so','2026-04-26','crypto_perps','/tmp/d.json','approved');"
    )
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    # 2 submitted, 1 under_review, 1 approved — substring check the rendering
    # is loose: either "2" near "submit" or in the count cell.
    assert "2" in body and "submit" in body.lower()


def test_spine_counts_strategy_side(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('s1','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s2','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s3','sig_x','paper_trading','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    # paper count cell should show 3
    assert "paper" in body.lower() and "3" in body


def test_spine_renders_last_action_when_transitions_exist(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_recent','researcher_so','2026-04-26','crypto_perps','/tmp/r.json','approved');"
        "INSERT INTO transitions (entity_type, entity_id, from_status, to_status, "
        "                         actor, occurred_at, reasoning) VALUES "
        "('signal','sig_recent','under_review','approved','qsd_so','2026-04-26T05:00:00Z','OK');"
    )
    body = client.get("/partials/cockpit/pipeline_spine").get_data(as_text=True)
    assert "sig_recent" in body
    assert "approved" in body.lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/dashboard/test_cockpit_pipeline_spine.py -v`
Expected: 404s.

- [ ] **Step 3: Implement the helper + route**

Append to `orchestrator/routes/cockpit.py`:

```python
def pipeline_counts_full(ledger_path) -> dict:
    """Counts for all 8 spine stages (3 signal + 5 strategy)."""
    import sqlite3
    con = sqlite3.connect(ledger_path)
    try:
        sig_counts = dict(con.execute(
            "SELECT status, COUNT(*) FROM signals GROUP BY status"
        ).fetchall())
        strat_counts = dict(con.execute(
            "SELECT stage, COUNT(*) FROM strategies GROUP BY stage"
        ).fetchall())
        return {
            "submit":               sig_counts.get("submitted", 0),
            "review":               sig_counts.get("under_review", 0),
            "approved":             sig_counts.get("approved", 0),
            "backtested":           strat_counts.get("backtested", 0),
            "paper_trading":        strat_counts.get("paper_trading", 0),
            "live_simulated":       strat_counts.get("live_simulated", 0),
            "live_pending_signoff": strat_counts.get("live_pending_signoff", 0),
            "live_real":            strat_counts.get("live_real", 0),
        }
    finally:
        con.close()


def _last_transition(ledger_path):
    """Newest transition row, or None."""
    import sqlite3
    con = sqlite3.connect(ledger_path)
    try:
        r = con.execute(
            "SELECT entity_id, to_status, actor, occurred_at "
            "FROM transitions ORDER BY transition_id DESC LIMIT 1"
        ).fetchone()
        return None if r is None else {
            "entity_id": r[0], "to_status": r[1],
            "actor": r[2], "occurred_at": r[3],
        }
    finally:
        con.close()


@bp.route("/partials/cockpit/pipeline_spine")
def pipeline_spine_partial():
    counts = pipeline_counts_full(L.LEDGER_PATH)
    last = _last_transition(L.LEDGER_PATH)
    return render_template("partials/cockpit/pipeline_spine.html",
                           counts=counts, last=last)
```

- [ ] **Step 4: Create the spine template**

Create `orchestrator/templates/partials/cockpit/pipeline_spine.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('PIPELINE') %}
<div class="cockpit-spine">
  {% set stages = [
    ('submit', 'submit'),
    ('review', 'review'),
    ('approved', 'approved'),
    ('backtested', 'backtested'),
    ('paper_trading', 'paper'),
    ('live_simulated', 'live_sim'),
    ('live_pending_signoff', 'signoff'),
    ('live_real', 'live_real'),
  ] %}
  {% for key, label in stages %}
    <div class="cockpit-spine__slot{% if key == 'live_real' %} cockpit-spine__slot--terminal{% endif %}"
         data-stage="{{ key }}">
      <div class="cockpit-spine__label">{{ label|upper }}</div>
      <div class="cockpit-spine__count">{{ counts[key] }}</div>
    </div>
    {% if not loop.last %}<div class="cockpit-spine__arrow">→</div>{% endif %}
  {% endfor %}
</div>
{% if last %}
  <p class="muted cockpit-spine__last">
    last: <span class="cockpit-spine__last-id">{{ last.entity_id }}</span>
    · {{ last.to_status }} · by {{ last.actor }} · {{ last.occurred_at[:19] }}
  </p>
{% endif %}
{% endcall %}
```

- [ ] **Step 5: Run test to verify it passes**

Run: `python -m pytest tests/dashboard/test_cockpit_pipeline_spine.py -v`
Expected: 5 passed.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/templates/partials/cockpit/pipeline_spine.html \
        tests/dashboard/test_cockpit_pipeline_spine.py
git commit -m "Cockpit redesign: pipeline spine zone (8 stages + last-transition footer)"
```

---

## Task 6: NOW PLAYING + AGENTS · LIVE zones (paired)

**Files:**
- Modify: `orchestrator/routes/cockpit.py` (add `now_playing` + `agents_live` partials)
- Create: `orchestrator/templates/partials/cockpit/now_playing.html`
- Create: `orchestrator/templates/partials/cockpit/agents_live.html`
- Test: `tests/dashboard/test_cockpit_now_playing.py`
- Test: `tests/dashboard/test_cockpit_agents_live.py`

NOW PLAYING shows the most recent in-flight session (with elapsed) or the last completed one. AGENTS · LIVE is a vertical list of all 5 registered agents with state + time-in-state.

- [ ] **Step 1: Write the failing tests for both**

Create `tests/dashboard/test_cockpit_now_playing.py`:

```python
"""NOW PLAYING — most recent in-flight session, or last completed."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta


def test_now_playing_route_returns_200(client):
    r = client.get("/partials/cockpit/now_playing")
    assert r.status_code == 200


def test_now_playing_shows_idle_when_no_sessions(client, fixture_ledger):
    body = client.get("/partials/cockpit/now_playing").get_data(as_text=True)
    assert "no session" in body.lower() or "idle" in body.lower()


def test_now_playing_shows_in_flight_session(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(minutes=14, seconds=32)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_alice','researcher','2026-04-25T00:00:00Z',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id) "
        f"VALUES ('researcher','-','{ts}','researcher_alice');"
    )
    body = client.get("/partials/cockpit/now_playing").get_data(as_text=True)
    assert "researcher_alice" in body
    # elapsed shown — minutes:seconds form
    assert "0:14" in body or "14:" in body


def test_now_playing_shows_last_completed_when_idle(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(hours=1)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    end_ts = (datetime.now(timezone.utc) - timedelta(minutes=30)
              ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('qsd_so','qsd','2026-04-25T00:00:00Z',1,500000,NULL);"
        f"INSERT INTO sessions (role, prompt, started_at, ended_at, agent_id) "
        f"VALUES ('qsd','-','{ts}','{end_ts}','qsd_so');"
    )
    body = client.get("/partials/cockpit/now_playing").get_data(as_text=True)
    assert "qsd_so" in body
    assert "last" in body.lower()
```

Create `tests/dashboard/test_cockpit_agents_live.py`:

```python
"""AGENTS · LIVE — vertical list of agents with state + time-in-state."""
from __future__ import annotations

import sqlite3


def test_agents_live_route_returns_200(client):
    r = client.get("/partials/cockpit/agents_live")
    assert r.status_code == 200


def test_agents_live_lists_all_registered_agents(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) VALUES "
        "('researcher_so','researcher','2026-04-25',1,500000,50),"
        "('qsd_so','qsd','2026-04-25',1,500000,NULL),"
        "('tech_so','tech','2026-04-25',1,500000,NULL);"
    )
    body = client.get("/partials/cockpit/agents_live").get_data(as_text=True)
    for aid in ("researcher_so", "qsd_so", "tech_so"):
        assert aid in body


def test_agents_live_shows_idle_when_no_sessions(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50)"
    ).connection.commit()
    body = client.get("/partials/cockpit/agents_live").get_data(as_text=True)
    assert "idle" in body.lower()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/dashboard/test_cockpit_now_playing.py tests/dashboard/test_cockpit_agents_live.py -v`
Expected: 404s on the 4 route-existence tests.

- [ ] **Step 3: Implement helpers + routes**

Append to `orchestrator/routes/cockpit.py`:

```python
def _now_playing_context(ledger_path):
    """Most recent in-flight session, or last completed if none in flight."""
    import sqlite3
    con = sqlite3.connect(ledger_path)
    try:
        in_flight = con.execute(
            "SELECT session_id, role, agent_id, started_at "
            "FROM sessions WHERE ended_at IS NULL "
            "ORDER BY datetime(started_at) DESC LIMIT 1"
        ).fetchone()
        if in_flight:
            return {"in_flight": True, "row": {
                "sid": in_flight[0], "role": in_flight[1],
                "agent_id": in_flight[2], "started_at": in_flight[3],
            }}
        last = con.execute(
            "SELECT session_id, role, agent_id, started_at, ended_at "
            "FROM sessions WHERE ended_at IS NOT NULL "
            "ORDER BY datetime(ended_at) DESC LIMIT 1"
        ).fetchone()
        if last:
            return {"in_flight": False, "row": {
                "sid": last[0], "role": last[1], "agent_id": last[2],
                "started_at": last[3], "ended_at": last[4],
            }}
        return {"in_flight": False, "row": None}
    finally:
        con.close()


def _agents_live_context(ledger_path):
    """List of {agent_id, role, state, time_in_state} — one per agent."""
    import sqlite3
    con = sqlite3.connect(ledger_path)
    try:
        agents = con.execute(
            "SELECT agent_id, role FROM agents WHERE active=1 "
            "ORDER BY role, agent_id"
        ).fetchall()
        in_flight = {
            r[0] for r in con.execute(
                "SELECT DISTINCT agent_id FROM sessions WHERE ended_at IS NULL"
            ).fetchall()
        }
        return [{
            "agent_id": a[0],
            "role": a[1],
            "state": "active" if a[0] in in_flight else "idle",
        } for a in agents]
    finally:
        con.close()


@bp.route("/partials/cockpit/now_playing")
def now_playing_partial():
    ctx = _now_playing_context(L.LEDGER_PATH)
    return render_template("partials/cockpit/now_playing.html", **ctx)


@bp.route("/partials/cockpit/agents_live")
def agents_live_partial():
    agents = _agents_live_context(L.LEDGER_PATH)
    return render_template("partials/cockpit/agents_live.html", agents=agents)
```

- [ ] **Step 4: Create both templates**

Create `orchestrator/templates/partials/cockpit/now_playing.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('NOW PLAYING') %}
{% if in_flight and row %}
  <p class="cockpit-now__head">
    <span class="status-dot" data-state="active"></span>
    {{ row.agent_id }} · sid {{ row.sid }} · {{ row.role }}
  </p>
  <p class="muted cockpit-now__elapsed"
     data-started-at="{{ row.started_at }}"
     data-elapsed-ticker>
    elapsed —
  </p>
{% elif row %}
  <p class="cockpit-now__head muted">— no session in flight</p>
  <div class="label" style="margin-top:8px">last activity</div>
  <p>{{ row.agent_id }} · {{ row.role }} · ended {{ row.ended_at[:19] }}</p>
{% else %}
  <p class="muted">— no sessions yet</p>
{% endif %}
{% endcall %}
```

Create `orchestrator/templates/partials/cockpit/agents_live.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('AGENTS · LIVE') %}
<table class="table">
  {{ m.table_header(['', 'agent', 'role', 'state']) }}
  <tbody>
  {% for a in agents %}
    <tr>
      <td>{{ m.status_dot(a.state) }}</td>
      <td>{{ a.agent_id }}</td>
      <td class="muted">{{ a.role }}</td>
      <td>{{ a.state }}</td>
    </tr>
  {% else %}
    <tr><td colspan="4" class="muted">— no agents registered —</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endcall %}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/dashboard/test_cockpit_now_playing.py tests/dashboard/test_cockpit_agents_live.py -v`
Expected: 7 passed.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/templates/partials/cockpit/now_playing.html \
        orchestrator/templates/partials/cockpit/agents_live.html \
        tests/dashboard/test_cockpit_now_playing.py \
        tests/dashboard/test_cockpit_agents_live.py
git commit -m "Cockpit redesign: NOW PLAYING + AGENTS LIVE zones (paired)"
```

---

## Task 7: Trading book zone (paper + live combined)

**Files:**
- Modify: `orchestrator/routes/cockpit.py`
- Create: `orchestrator/templates/partials/cockpit/trading_book.html`
- Test: `tests/dashboard/test_cockpit_trading_book.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_trading_book.py`:

```python
"""Trading book — paper sub-section + live sub-section in one panel."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/trading_book")
    assert r.status_code == 200


def test_paper_subsection_renders_strategies(client, fixture_ledger, monkeypatch):
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: ({"active": 1, "equity": 10527, "pnl": 527,
                  "pnl_pct": 5.27, "_initial": 10000.0},
                 [{"strategy_id": "strat_demo", "strategy_name": "DemoStrat",
                   "stage": "paper_trading", "venue_paper_id": "vp1",
                   "market": "BTC-PERP", "venue": "hyperliquid", "status": "live",
                   "initial_capital_usd": 10000, "paper_pnl_usd": 527,
                   "paper_sharpe": None, "paper_days_completed": 0,
                   "started_at": 0}]),
    )
    body = client.get("/partials/cockpit/trading_book").get_data(as_text=True)
    assert "PAPER" in body
    assert "strat_demo" in body
    assert "+527" in body or "527" in body


def test_live_subsection_renders_idle_message_when_zero(client, fixture_ledger):
    body = client.get("/partials/cockpit/trading_book").get_data(as_text=True)
    assert "LIVE" in body
    assert "no live capital deployed" in body.lower()


def test_live_subsection_renders_rows_when_present(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_l','researcher_so','2026-04-26','crypto_perps','/tmp/l.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path, strategy_name, "
        "                         live_capital_usd, live_pnl_usd) VALUES "
        "('strat_live','sig_l','live_real','2026-04-26','/tmp/s.py','LiveDemo',2500,12);"
    )
    body = client.get("/partials/cockpit/trading_book").get_data(as_text=True)
    assert "strat_live" in body
    assert "2,500" in body or "2500" in body
```

- [ ] **Step 2: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_trading_book.py -v`
Expected: 4 fails.

- [ ] **Step 3: Implement helper + route**

Append to `orchestrator/routes/cockpit.py`:

```python
def _live_strategies(ledger_path):
    import sqlite3
    con = sqlite3.connect(ledger_path)
    try:
        rows = [dict(zip(["strategy_id","strategy_name","stage",
                           "live_capital_usd","live_pnl_usd","live_sharpe",
                           "live_drawdown_pct","live_venue"], r))
                for r in con.execute(
            "SELECT strategy_id, strategy_name, stage, "
            "       COALESCE(live_capital_usd,0), COALESCE(live_pnl_usd,0), "
            "       live_sharpe, COALESCE(live_drawdown_pct,0), live_venue "
            "FROM strategies WHERE stage='live_real' "
            "ORDER BY created_at DESC")]
        return rows
    finally:
        con.close()


@bp.route("/partials/cockpit/trading_book")
def trading_book_partial():
    from orchestrator.routes.partials import _flint_paper_state
    paper_portfolio, paper_sessions = _flint_paper_state()
    paper_sessions = sorted(paper_sessions,
        key=lambda s: float(s.get("paper_pnl_usd") or 0), reverse=True)
    live = _live_strategies(L.LEDGER_PATH)
    live_total_capital = sum(float(r["live_capital_usd"] or 0) for r in live)
    live_total_pnl = sum(float(r["live_pnl_usd"] or 0) for r in live)
    return render_template(
        "partials/cockpit/trading_book.html",
        paper_portfolio=paper_portfolio,
        paper_sessions=paper_sessions,
        live=live,
        live_total_capital=live_total_capital,
        live_total_pnl=live_total_pnl,
    )
```

- [ ] **Step 4: Create the template**

Create `orchestrator/templates/partials/cockpit/trading_book.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('TRADING BOOK', heavy=True) %}
<div class="cockpit-tb__head">
  <span class="label">PAPER</span>
  active {{ paper_portfolio.active }} ·
  equity ${{ '{:,.0f}'.format(paper_portfolio.equity) }} ·
  pnl
  <span class="{{ 'num--pos' if paper_portfolio.pnl > 0 else ('num--neg' if paper_portfolio.pnl < 0 else '') }}" data-value>
    {{ '%+,.0f' % paper_portfolio.pnl }}
  </span>
  ({{ '%+.2f' % (paper_portfolio.pnl_pct or 0) }}%)
</div>
<table class="table">
  {{ m.table_header(['id','name','market','equity','PnL','sharpe','days']) }}
  <tbody>
  {% for s in paper_sessions %}
    <tr data-strategy-id="{{ s.strategy_id }}"
        hx-get="/partials/strategy/{{ s.strategy_id }}"
        hx-target="#drawer" hx-trigger="click">
      <td>{{ s.strategy_id }}</td>
      <td>{{ s.strategy_name or '—' }}</td>
      <td class="muted">{{ s.market }}</td>
      <td class="num">${{ '{:,.0f}'.format((s.initial_capital_usd or 0) + (s.paper_pnl_usd or 0)) }}</td>
      <td class="num {{ 'num--pos' if (s.paper_pnl_usd or 0)>0 else ('num--neg' if (s.paper_pnl_usd or 0)<0 else '') }}">
        {{ '%+.0f' % (s.paper_pnl_usd or 0) }}
      </td>
      <td class="num">{{ '%.2f' % s.paper_sharpe if s.paper_sharpe is not none else '—' }}</td>
      <td class="num">{{ s.paper_days_completed or 0 }}</td>
    </tr>
  {% else %}
    <tr><td colspan="7" class="muted">— no paper strategies —</td></tr>
  {% endfor %}
  </tbody>
</table>

<div class="cockpit-tb__head" style="margin-top:14px">
  <span class="label">LIVE</span>
  {% if live %}
    active {{ live|length }} ·
    capital ${{ '{:,.0f}'.format(live_total_capital) }} ·
    pnl
    <span class="{{ 'num--pos' if live_total_pnl > 0 else ('num--neg' if live_total_pnl < 0 else '') }}" data-value>
      {{ '%+,.0f' % live_total_pnl }}
    </span>
  {% endif %}
</div>
{% if live %}
  <table class="table">
    {{ m.table_header(['id','name','venue','capital','PnL','sharpe','dd%']) }}
    <tbody>
    {% for r in live %}
      <tr data-strategy-id="{{ r.strategy_id }}"
          hx-get="/partials/strategy/{{ r.strategy_id }}"
          hx-target="#drawer" hx-trigger="click">
        <td>{{ r.strategy_id }}</td>
        <td>{{ r.strategy_name or '—' }}</td>
        <td class="muted">{{ r.live_venue or '—' }}</td>
        <td class="num">${{ '{:,.0f}'.format(r.live_capital_usd or 0) }}</td>
        <td class="num {{ 'num--pos' if (r.live_pnl_usd or 0)>0 else ('num--neg' if (r.live_pnl_usd or 0)<0 else '') }}">
          {{ '%+.0f' % (r.live_pnl_usd or 0) }}
        </td>
        <td class="num">{{ '%.2f' % r.live_sharpe if r.live_sharpe is not none else '—' }}</td>
        <td class="num">{{ '%.2f' % r.live_drawdown_pct if r.live_drawdown_pct else '—' }}</td>
      </tr>
    {% endfor %}
    </tbody>
  </table>
{% else %}
  <p class="muted" style="margin-top:6px">— no live capital deployed —</p>
{% endif %}
{% endcall %}
```

- [ ] **Step 5: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_trading_book.py -v`
Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/templates/partials/cockpit/trading_book.html \
        tests/dashboard/test_cockpit_trading_book.py
git commit -m "Cockpit redesign: trading book zone (paper + live combined)"
```

---

## Task 8: SIGNALS · ALL + STRATEGIES · ALL history zones

**Files:**
- Modify: `orchestrator/routes/cockpit.py`
- Create: `orchestrator/templates/partials/cockpit/signals_all.html`
- Create: `orchestrator/templates/partials/cockpit/strategies_all.html`
- Test: `tests/dashboard/test_cockpit_signals_all.py`
- Test: `tests/dashboard/test_cockpit_strategies_all.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_signals_all.py`:

```python
"""SIGNALS · ALL — full history with status filter chips."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/signals_all")
    assert r.status_code == 200


def test_default_lists_every_signal(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','approved'),"
        "('sig_b','researcher_so','2026-04-26','crypto_perps','/tmp/b.json','rejected');"
    )
    body = client.get("/partials/cockpit/signals_all").get_data(as_text=True)
    assert "sig_a" in body and "sig_b" in body


def test_status_filter_narrows_results(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','approved'),"
        "('sig_b','researcher_so','2026-04-26','crypto_perps','/tmp/b.json','rejected');"
    )
    body = client.get("/partials/cockpit/signals_all?status=rejected").get_data(as_text=True)
    assert "sig_b" in body
    assert "sig_a" not in body


def test_filter_chips_present(client, fixture_ledger):
    body = client.get("/partials/cockpit/signals_all").get_data(as_text=True)
    for chip in ("all", "submitted", "under_review", "approved", "rejected"):
        assert chip in body.lower()


def test_row_is_clickable_via_drawer(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
    )
    body = client.get("/partials/cockpit/signals_all").get_data(as_text=True)
    assert 'hx-get="/partials/signal/sig_x"' in body
```

Create `tests/dashboard/test_cockpit_strategies_all.py`:

```python
"""STRATEGIES · ALL — full history with stage filter chips and Flint PnL overlay."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/strategies_all")
    assert r.status_code == 200


def test_default_lists_every_strategy(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('s1','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s2','sig_x','backtested','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/strategies_all").get_data(as_text=True)
    assert "s1" in body and "s2" in body


def test_stage_filter_narrows_results(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('s1','sig_x','paper_trading','2026-04-26','/tmp/s.py'),"
        "('s2','sig_x','backtested','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/strategies_all?stage=backtested").get_data(as_text=True)
    assert "s2" in body and "s1" not in body


def test_pnl_overlays_flint(client, fixture_ledger, monkeypatch):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_x','researcher_so','2026-04-26','crypto_perps','/tmp/x.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, venue_paper_id, "
        "                         created_at, artifact_path) VALUES "
        "('strat_07efecc0','sig_x','paper_trading','07efecc0','2026-04-26','/tmp/s.py');"
    )
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: ({"active":1,"equity":0,"pnl":0,"pnl_pct":0,"_initial":0},
                 [{"strategy_id":"strat_07efecc0","venue_paper_id":"07efecc0",
                   "paper_pnl_usd":527,"paper_sharpe":None,
                   "paper_days_completed":0}]),
    )
    body = client.get("/partials/cockpit/strategies_all").get_data(as_text=True)
    assert "+527" in body, "Flint PnL overlay missing on strategies_all"
```

- [ ] **Step 2: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_signals_all.py tests/dashboard/test_cockpit_strategies_all.py -v`
Expected: 8 fails.

- [ ] **Step 3: Implement helpers + routes**

Append to `orchestrator/routes/cockpit.py`:

```python
SIGNAL_STATUSES = ["all", "submitted", "under_review", "approved",
                   "rejected", "in_implementation", "live", "archived"]

STRATEGY_STAGES = ["all", "backtested", "paper_trading", "live_simulated",
                   "live_pending_signoff", "live_real", "paused", "killed"]


from flask import request


@bp.route("/partials/cockpit/signals_all")
def signals_all_partial():
    status = request.args.get("status") or None
    import sqlite3
    con = sqlite3.connect(L.LEDGER_PATH)
    try:
        if status and status != "all":
            rows = [dict(zip(["signal_id","researcher_id","status","created_at"], r))
                    for r in con.execute(
                "SELECT signal_id, researcher_id, status, created_at "
                "FROM signals WHERE status=? "
                "ORDER BY datetime(created_at) DESC", (status,))]
        else:
            rows = [dict(zip(["signal_id","researcher_id","status","created_at"], r))
                    for r in con.execute(
                "SELECT signal_id, researcher_id, status, created_at "
                "FROM signals ORDER BY datetime(created_at) DESC")]
    finally:
        con.close()
    return render_template("partials/cockpit/signals_all.html",
        signals=rows, status=status, statuses=SIGNAL_STATUSES)


@bp.route("/partials/cockpit/strategies_all")
def strategies_all_partial():
    stage = request.args.get("stage") or None
    import sqlite3
    from orchestrator.routes.partials import _flint_paper_state
    con = sqlite3.connect(L.LEDGER_PATH)
    try:
        if stage and stage != "all":
            rows = [dict(zip(["strategy_id","strategy_name","stage",
                              "oos_sharpe","paper_sharpe","paper_pnl_usd",
                              "paper_days_completed","venue_paper_id"], r))
                    for r in con.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, "
                "       paper_sharpe, paper_pnl_usd, paper_days_completed, "
                "       venue_paper_id "
                "FROM strategies WHERE stage=? "
                "ORDER BY datetime(stage_entered_at) DESC", (stage,))]
        else:
            rows = [dict(zip(["strategy_id","strategy_name","stage",
                              "oos_sharpe","paper_sharpe","paper_pnl_usd",
                              "paper_days_completed","venue_paper_id"], r))
                    for r in con.execute(
                "SELECT strategy_id, strategy_name, stage, oos_sharpe, "
                "       paper_sharpe, paper_pnl_usd, paper_days_completed, "
                "       venue_paper_id "
                "FROM strategies ORDER BY datetime(stage_entered_at) DESC")]
    finally:
        con.close()
    # Overlay Flint PnL like home_strategies does.
    try:
        _, sessions = _flint_paper_state()
        by_venue = {s.get("venue_paper_id"): s for s in sessions
                    if s.get("venue_paper_id")}
    except Exception:
        by_venue = {}
    for r in rows:
        v = r.get("venue_paper_id")
        if v and v in by_venue:
            fs = by_venue[v]
            r["paper_pnl_usd"] = fs.get("paper_pnl_usd")
            if fs.get("paper_sharpe") is not None:
                r["paper_sharpe"] = fs.get("paper_sharpe")
            if fs.get("paper_days_completed") is not None:
                r["paper_days_completed"] = fs.get("paper_days_completed")

    return render_template("partials/cockpit/strategies_all.html",
        strategies=rows, stage=stage, stages=STRATEGY_STAGES)
```

- [ ] **Step 4: Create the templates**

Create `orchestrator/templates/partials/cockpit/signals_all.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('SIGNALS · ALL') %}
<div class="stage-filter">
  {% for st in statuses %}
    <a href="?status={{ st if st != 'all' else '' }}"
       hx-get="/partials/cockpit/signals_all{% if st != 'all' %}?status={{ st }}{% endif %}"
       hx-target="#cockpit-signals-all"
       class="chip{% if (status or 'all') == st %} chip--on{% endif %}">{{ st }}</a>
  {% endfor %}
</div>
<div class="history-panel">
  <table class="table">
    {{ m.table_header(['id','researcher','status','created']) }}
    <tbody>
    {% for s in signals %}
      <tr data-signal-id="{{ s.signal_id }}"
          hx-get="/partials/signal/{{ s.signal_id }}"
          hx-target="#drawer" hx-trigger="click">
        <td>{{ s.signal_id }}</td>
        <td class="muted">{{ s.researcher_id }}</td>
        <td>{{ m.stage_pill(s.status) }}</td>
        <td class="muted">{{ s.created_at[:19] }}</td>
      </tr>
    {% else %}
      <tr><td colspan="4" class="muted">— no signals —</td></tr>
    {% endfor %}
    </tbody>
  </table>
</div>
{% endcall %}
```

Create `orchestrator/templates/partials/cockpit/strategies_all.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('STRATEGIES · ALL') %}
<div class="stage-filter">
  {% for st in stages %}
    <a href="?stage={{ st if st != 'all' else '' }}"
       hx-get="/partials/cockpit/strategies_all{% if st != 'all' %}?stage={{ st }}{% endif %}"
       hx-target="#cockpit-strategies-all"
       class="chip{% if (stage or 'all') == st %} chip--on{% endif %}">{{ st }}</a>
  {% endfor %}
</div>
<div class="history-panel">
  <table class="table">
    {{ m.table_header(['id','name','stage','OOS','PaperShp','PnL','days']) }}
    <tbody>
    {% for st in strategies %}
      <tr data-strategy-id="{{ st.strategy_id }}"
          hx-get="/partials/strategy/{{ st.strategy_id }}"
          hx-target="#drawer" hx-trigger="click">
        <td>{{ st.strategy_id }}</td>
        <td>{{ st.strategy_name or '—' }}</td>
        <td>{{ m.stage_pill(st.stage) }}</td>
        <td class="num">{{ '%.2f' % st.oos_sharpe if st.oos_sharpe is not none else '—' }}</td>
        <td class="num">{{ '%.2f' % st.paper_sharpe if st.paper_sharpe is not none else '—' }}</td>
        <td class="num {{ 'num--pos' if (st.paper_pnl_usd or 0)>0 else ('num--neg' if (st.paper_pnl_usd or 0)<0 else '') }}">
          {{ '%+.0f' % st.paper_pnl_usd if st.paper_pnl_usd is not none else '—' }}
        </td>
        <td class="num">{{ st.paper_days_completed or 0 }}</td>
      </tr>
    {% else %}
      <tr><td colspan="7" class="muted">— no strategies —</td></tr>
    {% endfor %}
    </tbody>
  </table>
</div>
{% endcall %}
```

- [ ] **Step 5: Add `.history-panel` CSS rule**

Append to `orchestrator/static/css/components.css`:

```css
/* History panels — internal scroll so they don't dominate the page. */
.history-panel { max-height: 22rem; overflow-y: auto; overflow-x: hidden; }
```

- [ ] **Step 6: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_signals_all.py tests/dashboard/test_cockpit_strategies_all.py -v`
Expected: 8 passed.

- [ ] **Step 7: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/templates/partials/cockpit/signals_all.html \
        orchestrator/templates/partials/cockpit/strategies_all.html \
        orchestrator/static/css/components.css \
        tests/dashboard/test_cockpit_signals_all.py \
        tests/dashboard/test_cockpit_strategies_all.py
git commit -m "Cockpit redesign: SIGNALS·ALL + STRATEGIES·ALL filterable history"
```

---

## Task 9: RECENT ACTIVITY + REJECTIONS zones (paired)

**Files:**
- Modify: `orchestrator/routes/cockpit.py`
- Create: `orchestrator/templates/partials/cockpit/recent_activity.html`
- Create: `orchestrator/templates/partials/cockpit/rejections.html`
- Test: `tests/dashboard/test_cockpit_recent_activity.py`
- Test: `tests/dashboard/test_cockpit_rejections.py`

These largely re-use existing helpers (`_audit_recent`, `_recent_rejections`).

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_recent_activity.py`:

```python
"""RECENT ACTIVITY — last 15 transitions."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/recent_activity")
    assert r.status_code == 200


def test_renders_recent_transitions(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_recent','researcher_so','2026-04-26','crypto_perps','/tmp/r.json','approved');"
        "INSERT INTO transitions (entity_type, entity_id, from_status, to_status, "
        "                         actor, occurred_at, reasoning) VALUES "
        "('signal','sig_recent','submitted','under_review','orchestrator','2026-04-26T05:00:00Z','OK'),"
        "('signal','sig_recent','under_review','approved','qsd_so','2026-04-26T05:01:00Z','OK');"
    )
    body = client.get("/partials/cockpit/recent_activity").get_data(as_text=True)
    assert "sig_recent" in body
    assert "approved" in body.lower()
    assert "qsd_so" in body
```

Create `tests/dashboard/test_cockpit_rejections.py`:

```python
"""REJECTIONS — last 12 with category rollup."""
from __future__ import annotations

import sqlite3


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/rejections")
    assert r.status_code == 200


def test_renders_recent_rejections(client, fixture_ledger):
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('qsd_so','qsd','2026-04-25',1,500000,NULL);"
        "INSERT INTO rejections (rejection_id, target_id, target_type, rejected_by, "
        "                         rejected_at, stage, category, reasoning) VALUES "
        "('rej1','sig_a','signal','qsd_so','2026-04-26T05:00:00Z',"
        "  'qsd_review','insufficient_economic_hypothesis','vague mechanism'),"
        "('rej2','sig_b','signal','qsd_so','2026-04-26T05:10:00Z',"
        "  'qsd_review','insufficient_economic_hypothesis','vague mechanism'),"
        "('rej3','sig_c','signal','qsd_so','2026-04-26T05:20:00Z',"
        "  'qsd_review','prelim_not_reproducible','sharpe diff > 0.3');"
    )
    body = client.get("/partials/cockpit/rejections").get_data(as_text=True)
    assert "insufficient_economic_hypothesis" in body
    assert "prelim_not_reproducible" in body
    # rollup count for category 2
    assert "2" in body and "1" in body
```

- [ ] **Step 2: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_recent_activity.py tests/dashboard/test_cockpit_rejections.py -v`
Expected: 4 fails.

- [ ] **Step 3: Implement routes**

Append to `orchestrator/routes/cockpit.py`:

```python
@bp.route("/partials/cockpit/recent_activity")
def recent_activity_partial():
    from orchestrator.routes.partials import _audit_recent
    events = _audit_recent(15)
    return render_template("partials/cockpit/recent_activity.html",
                           events=events)


@bp.route("/partials/cockpit/rejections")
def rejections_partial():
    from orchestrator.routes.partials import _recent_rejections
    rows, counts = _recent_rejections(12)
    return render_template("partials/cockpit/rejections.html",
                           rows=rows, counts=counts)
```

- [ ] **Step 4: Create templates**

Create `orchestrator/templates/partials/cockpit/recent_activity.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('RECENT ACTIVITY') %}
<table class="table">
  {{ m.table_header(['ts','actor','to','entity']) }}
  <tbody>
  {% for e in events %}
    <tr>
      <td class="muted">{{ e.at[:19] if e.at else '—' }}</td>
      <td>{{ e.actor }}</td>
      <td>{{ e.to_status if e.to_status else '—' }}</td>
      <td class="muted">{{ e.entity_id }}</td>
    </tr>
  {% else %}
    <tr><td colspan="4" class="muted">— no recent transitions —</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endcall %}
```

Create `orchestrator/templates/partials/cockpit/rejections.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('REJECTIONS · 12') %}
{% if counts %}
<div class="cockpit-rej__rollup muted">
  {% for cat, n in counts.items() %}
    <span class="cockpit-rej__chip">{{ cat }} <b>{{ n }}</b></span>
  {% endfor %}
</div>
{% endif %}
<table class="table">
  {{ m.table_header(['at','category','target']) }}
  <tbody>
  {% for r in rows %}
    <tr hx-get="/partials/signal/{{ r.target_id }}" hx-target="#drawer" hx-trigger="click">
      <td class="muted">{{ r.at[:19] if r.at else '—' }}</td>
      <td>{{ r.category }}</td>
      <td class="muted">{{ r.target_id }}</td>
    </tr>
  {% else %}
    <tr><td colspan="3" class="muted">— no rejections —</td></tr>
  {% endfor %}
  </tbody>
</table>
{% endcall %}
```

- [ ] **Step 5: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_recent_activity.py tests/dashboard/test_cockpit_rejections.py -v`
Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/templates/partials/cockpit/recent_activity.html \
        orchestrator/templates/partials/cockpit/rejections.html \
        tests/dashboard/test_cockpit_recent_activity.py \
        tests/dashboard/test_cockpit_rejections.py
git commit -m "Cockpit redesign: RECENT ACTIVITY + REJECTIONS zones (paired)"
```

---

## Task 10: FIRM COST LEDGER zone

**Files:**
- Modify: `orchestrator/routes/cockpit.py`
- Create: `orchestrator/templates/partials/cockpit/cost_ledger.html`
- Test: `tests/dashboard/test_cockpit_cost_ledger.py`

- [ ] **Step 1: Write the failing test**

Create `tests/dashboard/test_cockpit_cost_ledger.py`:

```python
"""FIRM COST LEDGER — token spend over windows + per-event ratios."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta


def test_route_returns_200(client):
    r = client.get("/partials/cockpit/cost_ledger")
    assert r.status_code == 200


def test_renders_today_week_inception(client, fixture_ledger):
    body = client.get("/partials/cockpit/cost_ledger").get_data(as_text=True)
    for label in ("today", "week", "inception"):
        assert label in body.lower()


def test_renders_token_count_and_dollar_for_today(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(hours=1)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        f"VALUES ('researcher','-','{ts}','researcher_so',427000);"
    )
    body = client.get("/partials/cockpit/cost_ledger").get_data(as_text=True)
    assert "427K" in body or "427,000" in body
    # 427_000 * 0.000003 = 1.281 → "$1.28"
    assert "$1.28" in body or "1.28" in body


def test_renders_per_accepted_signal_when_acceptances_exist(client, fixture_ledger):
    ts = (datetime.now(timezone.utc) - timedelta(hours=1)
          ).isoformat(timespec="microseconds").replace("+00:00", "Z")
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        f"INSERT INTO sessions (role, prompt, started_at, agent_id, tokens_used) "
        f"VALUES ('researcher','-','{ts}','researcher_so',1000000);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_a','researcher_so','2026-04-26','crypto_perps','/tmp/a.json','approved');"
    )
    body = client.get("/partials/cockpit/cost_ledger").get_data(as_text=True)
    assert "spend / accepted" in body.lower() or "per accepted" in body.lower()
    assert "$3.00" in body or "3.00" in body  # 1M * 0.000003 / 1 = 3.00
```

- [ ] **Step 2: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_cost_ledger.py -v`
Expected: 4 fails.

- [ ] **Step 3: Implement route**

Append to `orchestrator/routes/cockpit.py`:

```python
@bp.route("/partials/cockpit/cost_ledger")
def cost_ledger_partial():
    cost = token_cost_summary(L.LEDGER_PATH)
    cost["today_str"] = _format_tokens(int(cost["today_tokens"]))
    cost["week_str"] = _format_tokens(int(cost["week_tokens"]))
    cost["inception_str"] = _format_tokens(int(cost["inception_tokens"]))
    return render_template("partials/cockpit/cost_ledger.html", **cost)
```

- [ ] **Step 4: Create the template**

Create `orchestrator/templates/partials/cockpit/cost_ledger.html`:

```jinja
{% import 'macros.html' as m %}
{% call m.panel('FIRM COST LEDGER') %}
<table class="table">
  {{ m.table_header(['window','tokens','cost','ratio']) }}
  <tbody>
    <tr>
      <td>today</td>
      <td class="num" data-value>{{ today_str }}</td>
      <td class="num" data-value>${{ '%.2f' % today_cost_usd }}</td>
      <td class="muted">spend / accepted signal
        <b>{{ '$%.2f' % per_accepted_signal_usd if per_accepted_signal_usd is not none else '—' }}</b></td>
    </tr>
    <tr>
      <td>week</td>
      <td class="num" data-value>{{ week_str }}</td>
      <td class="num" data-value>${{ '%.2f' % week_cost_usd }}</td>
      <td class="muted">spend / promoted strat
        <b>{{ '$%.2f' % per_promoted_strat_usd if per_promoted_strat_usd is not none else '—' }}</b></td>
    </tr>
    <tr>
      <td>inception</td>
      <td class="num" data-value>{{ inception_str }}</td>
      <td class="num" data-value>${{ '%.2f' % inception_cost_usd }}</td>
      <td></td>
    </tr>
  </tbody>
</table>
{% endcall %}
```

- [ ] **Step 5: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_cost_ledger.py -v`
Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/routes/cockpit.py \
        orchestrator/templates/partials/cockpit/cost_ledger.html \
        tests/dashboard/test_cockpit_cost_ledger.py
git commit -m "Cockpit redesign: FIRM COST LEDGER zone (windowed tokens + ratios)"
```

---

## Task 11: Hero buttons wiring + keybindings

**Files:**
- Create: `orchestrator/static/js/cockpit-keybinds.js`
- Modify: `orchestrator/templates/base.html` (load the JS module)
- Test: `tests/dashboard/test_cockpit_buttons.py`

The buttons hit the existing `/api/command` endpoint. The JS wires `f`/`h`/`s` keybindings + a 5-second client-side debounce on FORCE TICK.

- [ ] **Step 1: Write the failing tests**

Create `tests/dashboard/test_cockpit_buttons.py`:

```python
"""Hero buttons + keybindings — HTML wiring invariants."""
from __future__ import annotations


def test_hero_html_has_force_tick_button(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert 'id="btn-force-tick"' in body
    assert 'data-key="f"' in body


def test_hero_html_has_halt_button(client, fixture_ledger):
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert 'id="btn-halt-toggle"' in body
    assert 'data-key="h"' in body


def test_signoff_button_only_when_pending(client, fixture_ledger):
    """No signoff button when pending=0."""
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert 'id="btn-signoff"' not in body


def test_signoff_button_appears_when_pending(client, fixture_ledger):
    import sqlite3
    sqlite3.connect(fixture_ledger).executescript(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active, "
        "                                daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25',1,500000,50);"
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status) VALUES "
        "('sig_p','researcher_so','2026-04-26','crypto_perps','/tmp/p.json','approved');"
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) VALUES "
        "('strat_p','sig_p','live_pending_signoff','2026-04-26','/tmp/s.py');"
    )
    body = client.get("/partials/cockpit/hero").get_data(as_text=True)
    assert 'id="btn-signoff"' in body
    assert 'href="/kiosk"' in body


def test_keybind_module_loaded_on_home(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "cockpit-keybinds.js" in body
```

- [ ] **Step 2: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_buttons.py -v`
Expected: keybind-loaded test fails (and signoff-when-pending test fails because Hero context derivation isn't wired with parent signal — should already work after Task 4).

- [ ] **Step 3: Create the JS module**

Create `orchestrator/static/js/cockpit-keybinds.js`:

```javascript
// Cockpit keybindings + button wiring.
//
// f / h / s map to the three hero buttons. Tick has a 5s debounce so a
// demo audience mashing the button can't spam the scheduler. Buttons hit
// the existing /api/command endpoint via fetch; visible feedback is a
// label flip ('TICKING…' or 'HALTING…') for the inflight window.

const FORCE_TICK_DEBOUNCE_MS = 5000;

let _tickInFlight = false;

function postCommand(command) {
  return fetch('/api/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command }),
  });
}

function wireButtons() {
  const tickBtn = document.getElementById('btn-force-tick');
  if (tickBtn) {
    tickBtn.addEventListener('click', async () => {
      if (_tickInFlight || tickBtn.disabled) return;
      _tickInFlight = true;
      const original = tickBtn.textContent;
      tickBtn.textContent = '[ TICKING… ]';
      try { await postCommand('tick'); } catch (_) {}
      setTimeout(() => {
        tickBtn.textContent = original;
        _tickInFlight = false;
      }, FORCE_TICK_DEBOUNCE_MS);
    });
  }
  const haltBtn = document.getElementById('btn-halt-toggle');
  if (haltBtn) {
    haltBtn.addEventListener('click', async () => {
      const isHalt = haltBtn.textContent.includes('HALT');
      const cmd = isHalt ? 'halt' : 'resume';
      const original = haltBtn.textContent;
      haltBtn.textContent = isHalt ? '[ HALTING… ]' : '[ RESUMING… ]';
      try { await postCommand(cmd); } catch (_) {}
      // The hero will refresh on its next htmx tick (5s) and update label.
      setTimeout(() => { haltBtn.textContent = original; }, 1500);
    });
  }
}

function wireKeybinds() {
  document.addEventListener('keydown', (ev) => {
    // Ignore typing in inputs / textareas / contenteditable
    const t = ev.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    // Don't fire when modifier keys are held (those belong to the OS/browser)
    if (ev.metaKey || ev.ctrlKey || ev.altKey) return;
    const key = ev.key.toLowerCase();
    const btn = document.querySelector(`[data-key="${key}"]`);
    if (btn) { ev.preventDefault(); btn.click(); }
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => { wireButtons(); wireKeybinds(); });
} else {
  wireButtons(); wireKeybinds();
}

// Re-wire after every htmx swap (hero re-renders every 5s).
document.body.addEventListener('htmx:afterSwap', () => { wireButtons(); });
```

- [ ] **Step 4: Load the module on home**

Modify `orchestrator/templates/home.html` (current line 3 area) — but home.html is going to be rewritten in Task 12. To unblock the test now, load the module from `base.html` instead. Open `orchestrator/templates/base.html` and find the `<script>` block where existing modules load. Add:

```jinja
<script src="/static/js/cockpit-keybinds.js" type="module" defer></script>
```

- [ ] **Step 5: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_buttons.py -v`
Expected: 5 passed.

- [ ] **Step 6: Commit**

```bash
git add orchestrator/static/js/cockpit-keybinds.js \
        orchestrator/templates/base.html \
        tests/dashboard/test_cockpit_buttons.py
git commit -m "Cockpit redesign: hero buttons + f/h/s keybindings via /api/command"
```

---

## Task 12: Layout assembly + retire old panels

**Files:**
- Modify: `orchestrator/templates/home.html` (full rewrite)
- Modify: `orchestrator/routes/home.py` (drop unused helper imports)
- Create: `orchestrator/static/css/pages/cockpit.css` (zone layouts)
- Modify: `orchestrator/static/css/pages/home.css` or replace with a thin import of cockpit.css
- Test: `tests/dashboard/test_cockpit_layout.py` — integration: home renders all 8 zones in order, retired zones gone

- [ ] **Step 1: Write the failing integration test**

Create `tests/dashboard/test_cockpit_layout.py`:

```python
"""Cockpit layout — / page renders all 8 zones in order, retired zones gone."""
from __future__ import annotations


def test_home_renders_all_eight_zones_in_order(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    # Markers (panel titles) we expect to find, in order
    markers = [
        "FIRM ▸ AUTONOMOUS",      # hero
        "PIPELINE",                # spine
        "NOW PLAYING",             # zone 4
        "AGENTS · LIVE",           # zone 5
        "TRADING BOOK",            # zone 6
        "SIGNALS · ALL",           # zone 7
        "STRATEGIES · ALL",        # zone 8
        "RECENT ACTIVITY",         # zone 9
        "REJECTIONS",              # zone 10
        "FIRM COST LEDGER",        # zone 11
    ]
    last_idx = -1
    for label in markers:
        idx = body.find(label)
        assert idx >= 0, f"home is missing zone marker {label!r}"
        assert idx > last_idx, f"zone {label!r} is out of order"
        last_idx = idx


def test_retired_panels_no_longer_on_home(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    retired = [
        "AGENTS · LIVE TOPOLOGY",
        "AGENT HEARTBEAT",
        "SESSIONS IN FLIGHT",
        "AGENTS · ROSTER",
        "AUDIT · LAST 15",
        "PAPER · BOOK SUMMARY",
        "LIVE · REAL CAPITAL",
        "PROMOTION PIPELINE",      # promoted to PIPELINE spine
        "LIVE TICKER",
        "VITALS",                  # vitals fold into hero
    ]
    for r in retired:
        assert r not in body, f"retired panel {r!r} is still on home"


def test_status_strip_kept(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "/partials/status_strip" in body
```

- [ ] **Step 2: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_layout.py -v`
Expected: 3 fails — old home still rendering.

- [ ] **Step 3: Rewrite `orchestrator/templates/home.html`**

Replace the entire file:

```jinja
{% extends "base.html" %}
{% block css %}<link rel="stylesheet" href="/static/css/pages/cockpit.css">{% endblock %}
{% block content %}

<div id="cockpit-hero" class="cockpit-zone"
     hx-get="/partials/cockpit/hero" hx-trigger="every 5s, flint-ws-poke from:body" hx-swap="innerHTML">
  {% include 'partials/cockpit/hero.html' %}
</div>

<div id="cockpit-pipeline" class="cockpit-zone"
     hx-get="/partials/cockpit/pipeline_spine" hx-trigger="every 5s, flint-ws-poke from:body" hx-swap="innerHTML">
  {% include 'partials/cockpit/pipeline_spine.html' %}
</div>

<div class="cockpit-row">
  <div id="cockpit-now-playing" class="cockpit-zone"
       hx-get="/partials/cockpit/now_playing" hx-trigger="every 3s" hx-swap="innerHTML">
    {% include 'partials/cockpit/now_playing.html' %}
  </div>
  <div id="cockpit-agents-live" class="cockpit-zone"
       hx-get="/partials/cockpit/agents_live" hx-trigger="every 5s" hx-swap="innerHTML">
    {% include 'partials/cockpit/agents_live.html' %}
  </div>
</div>

<div id="cockpit-trading-book" class="cockpit-zone"
     hx-get="/partials/cockpit/trading_book" hx-trigger="every 10s, flint-ws-poke from:body" hx-swap="innerHTML">
  {% include 'partials/cockpit/trading_book.html' %}
</div>

<div class="cockpit-row">
  <div id="cockpit-signals-all" class="cockpit-zone"
       hx-get="/partials/cockpit/signals_all" hx-trigger="every 10s" hx-swap="innerHTML">
    {% include 'partials/cockpit/signals_all.html' %}
  </div>
  <div id="cockpit-strategies-all" class="cockpit-zone"
       hx-get="/partials/cockpit/strategies_all" hx-trigger="every 10s, flint-ws-poke from:body" hx-swap="innerHTML">
    {% include 'partials/cockpit/strategies_all.html' %}
  </div>
</div>

<div class="cockpit-row">
  <div id="cockpit-recent-activity" class="cockpit-zone"
       hx-get="/partials/cockpit/recent_activity" hx-trigger="every 5s" hx-swap="innerHTML">
    {% include 'partials/cockpit/recent_activity.html' %}
  </div>
  <div id="cockpit-rejections" class="cockpit-zone"
       hx-get="/partials/cockpit/rejections" hx-trigger="every 15s" hx-swap="innerHTML">
    {% include 'partials/cockpit/rejections.html' %}
  </div>
</div>

<div id="cockpit-cost-ledger" class="cockpit-zone"
     hx-get="/partials/cockpit/cost_ledger" hx-trigger="every 30s" hx-swap="innerHTML">
  {% include 'partials/cockpit/cost_ledger.html' %}
</div>

<aside id="drawer" class="drawer"></aside>
{% endblock %}
```

- [ ] **Step 4: Slim `orchestrator/routes/home.py` — server-side initial-render context for the included partials**

Replace the body of `home()` with:

```python
@bp.route("/")
def home():
    from orchestrator.routes.cockpit import (
        _hero_context, pipeline_counts_full, _last_transition,
        _now_playing_context, _agents_live_context,
        _live_strategies, token_cost_summary,
        SIGNAL_STATUSES, STRATEGY_STAGES, _format_tokens,
    )
    from orchestrator.routes.partials import (
        _flint_paper_state, _audit_recent, _recent_rejections,
    )
    import sqlite3

    ledger_path = L.LEDGER_PATH
    hero = _hero_context(ledger_path)
    pipeline_counts = pipeline_counts_full(ledger_path)
    last_transition = _last_transition(ledger_path)
    now_playing = _now_playing_context(ledger_path)
    agents = _agents_live_context(ledger_path)
    portfolio, sessions = _flint_paper_state()
    paper_sessions = sorted(sessions,
        key=lambda s: float(s.get("paper_pnl_usd") or 0), reverse=True)
    live = _live_strategies(ledger_path)
    live_total_capital = sum(float(r["live_capital_usd"] or 0) for r in live)
    live_total_pnl = sum(float(r["live_pnl_usd"] or 0) for r in live)
    con = sqlite3.connect(ledger_path)
    try:
        signals_all = [dict(zip(["signal_id","researcher_id","status","created_at"], r))
                       for r in con.execute(
            "SELECT signal_id, researcher_id, status, created_at "
            "FROM signals ORDER BY datetime(created_at) DESC")]
        strategies_all = [dict(zip(["strategy_id","strategy_name","stage",
                                     "oos_sharpe","paper_sharpe","paper_pnl_usd",
                                     "paper_days_completed","venue_paper_id"], r))
                          for r in con.execute(
            "SELECT strategy_id, strategy_name, stage, oos_sharpe, "
            "       paper_sharpe, paper_pnl_usd, paper_days_completed, "
            "       venue_paper_id "
            "FROM strategies ORDER BY datetime(stage_entered_at) DESC")]
    finally:
        con.close()
    by_venue = {s.get("venue_paper_id"): s for s in sessions if s.get("venue_paper_id")}
    for r in strategies_all:
        v = r.get("venue_paper_id")
        if v and v in by_venue:
            fs = by_venue[v]
            r["paper_pnl_usd"] = fs.get("paper_pnl_usd")
            if fs.get("paper_sharpe") is not None:
                r["paper_sharpe"] = fs.get("paper_sharpe")
            if fs.get("paper_days_completed") is not None:
                r["paper_days_completed"] = fs.get("paper_days_completed")

    audit_events = _audit_recent(15)
    rejection_rows, rejection_counts = _recent_rejections(12)
    cost = token_cost_summary(ledger_path)
    cost["today_str"] = _format_tokens(int(cost["today_tokens"]))
    cost["week_str"] = _format_tokens(int(cost["week_tokens"]))
    cost["inception_str"] = _format_tokens(int(cost["inception_tokens"]))

    return render_template("home.html",
        active_page="home",
        # Hero
        **hero,
        # Pipeline
        counts=pipeline_counts,
        last=last_transition,
        # Now Playing
        in_flight=now_playing.get("in_flight"),
        row=now_playing.get("row"),
        # Agents Live
        agents=agents,
        # Trading book
        paper_portfolio=portfolio,
        paper_sessions=paper_sessions,
        live=live,
        live_total_capital=live_total_capital,
        live_total_pnl=live_total_pnl,
        # Signals · All / Strategies · All
        signals=signals_all,
        status=None,
        statuses=SIGNAL_STATUSES,
        strategies=strategies_all,
        stage=None,
        stages=STRATEGY_STAGES,
        # Recent / Rejections
        events=audit_events,
        rows=rejection_rows,
        counts_rej=rejection_counts,
        # Cost ledger
        **cost,
    )
```

(Replace the entire existing body. Keep the existing `bp = Blueprint(...)` and decorator.)

- [ ] **Step 5: Create cockpit.css**

Create `orchestrator/static/css/pages/cockpit.css`:

```css
/* Cockpit page layout — inherits Theme A/B/C from components.css.
   This file just lays out zone containers. */

.cockpit-zone { margin-bottom: 12px; }

.cockpit-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
  margin-bottom: 12px;
}

/* Hero ----------------------------------------------------------------- */
.cockpit-hero { position: relative; padding: 4px 0; }
.cockpit-hero__clock {
  position: absolute; top: 0; right: 0;
  font-size: 10px; color: var(--ghost); letter-spacing: var(--track-label);
}
.cockpit-hero__grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 6px 24px;
  margin-top: 12px;
}
.cockpit-hero__row { display: flex; gap: 8px; align-items: baseline; font-size: 13px; }
.cockpit-hero__val { color: var(--phosphor-hi); font-variant-numeric: tabular-nums; }
.cockpit-hero__pct { font-variant-numeric: tabular-nums; }
.cockpit-hero__buttons { display: flex; gap: 8px; margin-top: 14px; }
.cockpit-btn {
  background: transparent; border: 1px solid var(--phosphor-xlo);
  color: var(--phosphor); font-family: var(--font-mono); font-size: 11px;
  padding: 4px 10px; cursor: pointer; letter-spacing: .06em;
  text-transform: uppercase; text-decoration: none;
}
.cockpit-btn:hover:not([disabled]) { color: var(--phosphor-hi); border-color: var(--phosphor); }
.cockpit-btn[disabled] { color: var(--ghost-dim); border-color: var(--ghost-dim); cursor: not-allowed; }
.cockpit-btn--pending { color: var(--phosphor-hi); text-shadow: 0 0 4px var(--phosphor-d); }

/* Pipeline spine ------------------------------------------------------- */
.cockpit-spine { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.cockpit-spine__slot {
  display: flex; flex-direction: column; align-items: center; gap: 2px;
  padding: 4px 8px; min-width: 78px;
  border: 1px solid var(--ghost-dim);
}
.cockpit-spine__slot--terminal { border-color: var(--phosphor); color: var(--phosphor-hi); text-shadow: 0 0 4px var(--phosphor-d); }
.cockpit-spine__slot:hover { cursor: pointer; border-color: var(--phosphor-lo); }
.cockpit-spine__label { font-size: 9px; color: var(--ghost); letter-spacing: var(--track-label); text-transform: uppercase; }
.cockpit-spine__count { font-size: 16px; color: var(--phosphor); font-variant-numeric: tabular-nums; }
.cockpit-spine__arrow { color: var(--ghost); font-size: 14px; }
.cockpit-spine__last { margin-top: 6px; font-size: 11px; }
.cockpit-spine__last-id { color: var(--phosphor); }

/* Trading book --------------------------------------------------------- */
.cockpit-tb__head { font-size: 12px; }

/* Now playing --------------------------------------------------------- */
.cockpit-now__head { font-size: 13px; }
.cockpit-now__elapsed { font-size: 11px; }

/* Rejection rollup ---------------------------------------------------- */
.cockpit-rej__rollup { display: flex; gap: 12px; margin-bottom: 8px; flex-wrap: wrap; }
.cockpit-rej__chip { font-size: 11px; }
.cockpit-rej__chip b { color: var(--phosphor); margin-left: 4px; }
```

- [ ] **Step 6: Run tests**

Run: `python -m pytest tests/dashboard/test_cockpit_layout.py -v`
Expected: 3 passed.

- [ ] **Step 7: Run the full suite to catch regressions**

Run: `python -m pytest tests/ -q`
Expected: all green except possibly tests targeting the OLD home (delete those — see Step 8).

- [ ] **Step 8: Delete tests pinning the old home layout**

Search and delete (only if they assert old-layout invariants):

```bash
grep -l "AGENTS · LIVE TOPOLOGY\|AGENT HEARTBEAT\|VITALS panel" tests/dashboard/ -r
```

Inspect each match. If a test asserts an old panel title is on `/`, either delete it or rewrite for the new layout. Tests that probe `/partials/...` partials directly stay.

- [ ] **Step 9: Run the full suite again**

Run: `python -m pytest tests/ -q`
Expected: all green.

- [ ] **Step 10: Visual smoke**

Restart the dashboard:

```bash
pkill -f "port=5050"; sleep 1
(python -c "from orchestrator.dashboard import create_app; create_app().run(host='127.0.0.1', port=5050, threaded=True, debug=False, use_reloader=False)" > /tmp/dash.log 2>&1 &)
sleep 3
```

Open http://127.0.0.1:5050/ in a browser. Confirm:
- Hero appears at the top with cycle state, equity, cost, buttons.
- Pipeline spine shows 8 slots with arrows.
- NOW PLAYING + AGENTS LIVE side-by-side.
- Trading book has PAPER and LIVE sub-sections.
- SIGNALS · ALL + STRATEGIES · ALL with filter chips.
- RECENT ACTIVITY + REJECTIONS side-by-side.
- FIRM COST LEDGER at the bottom.
- Old panels (VITALS, AGENT HEARTBEAT, etc.) are gone.

- [ ] **Step 11: Commit**

```bash
git add orchestrator/templates/home.html \
        orchestrator/routes/home.py \
        orchestrator/static/css/pages/cockpit.css \
        tests/dashboard/test_cockpit_layout.py
git commit -m "Cockpit redesign: assemble 8-zone layout on / + retire old home panels"
```

- [ ] **Step 12: Optional cleanup pass — delete dead helpers and templates**

If this task block is approved end-to-end, do a one-shot dead-code pass:

```bash
git grep -n "_agents_heartbeat\|_agents_roster_compact\|_sessions_in_flight\|_ticker\b" orchestrator/
```

Anything still referenced (e.g., `/agents` or `/log` pages) keeps; anything referenced ONLY by `home.py` (now removed) can be deleted from `partials.py`. Same for now-orphan templates:

```bash
git grep -n "agents_heartbeat.html\|sessions_in_flight.html\|home_agents.html\|home_audit.html\|home_paper.html\|home_live.html\|home_signals.html\|home_strategies.html\|home_rejections.html\|pipeline.html\|ticker.html\|vitals.html" orchestrator/
```

Delete any template file with zero remaining references. If a template is still used by `/agents` or `/explainer`, leave it alone.

Run `python -m pytest tests/ -q` after deletions.

```bash
git add -A
git commit -m "Cockpit redesign: drop dead helpers + orphan templates"
```

---

## Self-review notes

- **Spec coverage**:
  - Status strip kept → no task needed (existing partial).
  - Hero (cycle state + equity + cost + buttons) → Tasks 2, 3, 4, 11.
  - Pipeline spine → Task 5.
  - NOW PLAYING + AGENTS LIVE → Task 6.
  - Trading book → Task 7.
  - SIGNALS · ALL + STRATEGIES · ALL → Task 8.
  - RECENT ACTIVITY + REJECTIONS → Task 9.
  - FIRM COST LEDGER → Task 10.
  - Layout assembly + cleanup → Task 12.
  - Buttons + keybindings → Task 11.

- **Live capital eventual presence** (per the operator clarification): handled in Task 7's TRADING BOOK template — LIVE sub-section always renders; collapses to one-line `— no live capital deployed —` when zero, otherwise shows live rows with capital, PnL, sharpe, drawdown.

- **Bloomberg familiarity** preserved by inheriting Theme A/B/C styling, status strip, monospace, ASCII corners — no separate task needed.

- **Pipeline drawer dispatch (signal-vs-strategy)**: deferred. Spec mentions clicking a stage on the spine should open a drawer of items in that stage. To stay tight, Task 5 ships counts only — the click-to-drawer behavior can layer on top in a follow-up. Not blocking the demo.

- **Cycle state TRADING heuristic** uses `last_paper_poll_ts` within 2 minutes; this is approximate. A smarter version checks for a fill in the last 60s (per spec) but requires a join against `paper_fills` — punted.

- **Type / name consistency**: every helper introduced in Task 2-3 (e.g., `derive_cycle_state`, `token_cost_summary`, `TOKEN_COST_USD`) is referenced by exact name in Tasks 4, 10, 12. Same for `_now_playing_context`, `_agents_live_context`, `_live_strategies`, `_format_tokens`, `pipeline_counts_full`, `_last_transition`, `_hero_context`, `SIGNAL_STATUSES`, `STRATEGY_STAGES`.
