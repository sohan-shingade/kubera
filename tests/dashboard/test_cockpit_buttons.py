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


def test_keybind_module_uses_event_delegation_not_per_button_attach(client):
    """Defend against the listener-leak bug: the JS module must NOT
    register click handlers on individual buttons via getElementById +
    addEventListener — that pattern over-attaches on every htmx:afterSwap.
    Instead, a single delegated handler on document.body should dispatch
    by id."""
    body = client.get("/static/js/cockpit-keybinds.js").get_data(as_text=True)
    # No `htmx:afterSwap` re-wire (was the source of the leak)
    assert "htmx:afterSwap" not in body, \
        "module re-wires on htmx:afterSwap — listener leak risk"
    # Confirm event delegation pattern in place
    assert "document.addEventListener('click'" in body or \
           'document.addEventListener("click"' in body, \
        "module is missing the delegated click listener on document"
