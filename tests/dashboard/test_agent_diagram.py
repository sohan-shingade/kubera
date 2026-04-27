import re
import sqlite3

from orchestrator.ledger import seed_test_parents


def test_agent_diagram_renders_one_box_per_agent(client, fixture_ledger):
    # Seed 3 researchers via seed_test_parents (which inserts into agents with role='researcher')
    seed_test_parents(fixture_ledger, researcher_id="researcher_so")
    seed_test_parents(fixture_ledger, researcher_id="researcher_bob")
    seed_test_parents(fixture_ledger, researcher_id="researcher_xy")
    # Insert qsd / tech / qt agents directly (seed_test_parents only seeds researchers)
    conn = sqlite3.connect(fixture_ledger)
    for aid, role in [("qsd_so", "qsd"), ("tech_so", "tech"), ("qt_so", "qt")]:
        conn.execute(
            "INSERT OR IGNORE INTO agents (agent_id, role, created_at, active) "
            "VALUES (?, ?, '2026-04-24T00:00:00Z', 1)", (aid, role))
    conn.commit()
    conn.close()
    body = client.get("/partials/agent_diagram").get_data(as_text=True)
    for aid in ["researcher_so", "researcher_bob", "researcher_xy", "qsd_so", "tech_so", "qt_so"]:
        assert f'data-agent-id="{aid}"' in body, f"missing box for {aid}"


def test_agent_diagram_active_state_when_in_flight(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="researcher_active")
    # Insert a session row with agent_id set and ended_at NULL to simulate in-flight
    conn = sqlite3.connect(fixture_ledger)
    conn.execute(
        "INSERT INTO sessions (role, prompt, started_at, session_key, agent_id) "
        "VALUES ('researcher', '', '2026-04-24T00:00:00Z', 'sess_diag_active', 'researcher_active')"
    )
    conn.commit()
    conn.close()
    body = client.get("/partials/agent_diagram").get_data(as_text=True)
    # The specific agent's box has data-state="active"
    match = re.search(r'data-agent-id="researcher_active"[^>]*data-state="(\w+)"', body)
    assert match and match.group(1) == "active", f"expected active, got {match}"


def test_agent_diagram_empty_role_renders_placeholder(client, fixture_ledger):
    body = client.get("/partials/agent_diagram").get_data(as_text=True)
    # With a fresh fixture (no agents registered), every role column should appear
    # and show the placeholder text since there are no agents.
    for role in ["researcher", "qsd", "tech", "qt"]:
        assert f'data-role="{role}"' in body
    # Fresh fixture has no agents, so all columns should show the empty placeholder
    assert "— no researcher —" in body
    assert "— no qsd —" in body
    assert "— no tech —" in body
    assert "— no qt —" in body
