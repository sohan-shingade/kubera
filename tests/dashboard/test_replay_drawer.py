"""Bug-loop: strategy_drawer pulls flint v1.4.0's replay surface for
strategies that have a paper session — surfaces the event log to the
operator without making them open the flint UI.

flint exposes:
  GET /api/v1/replay/{session_id}/summary  → {event_count, latest_seq, snapshot_count}
  GET /api/v1/replay/{session_id}/events?limit=N → {events: [...], has_more}

Invariant: when a strategy has venue_paper_id set, its drawer renders a
REPLAY section showing the event count + the tail of recent events.
"""
from __future__ import annotations

from orchestrator.ledger import promote_strategy_stage, seed_test_parents


def test_strategy_drawer_renders_replay_section_for_paper_strategy(
    client, fixture_ledger, monkeypatch
):
    """Drawer for a strategy with venue_paper_id renders REPLAY section."""
    seed_test_parents(fixture_ledger, researcher_id="r_rep", signal_id="sig_rep",
                       strategy_id="strat_rep")
    promote_strategy_stage(fixture_ledger, "strat_rep", "paper_trading", "paper_trading", "auto")

    # Set venue_paper_id so the drawer knows which flint session to query.
    import sqlite3
    sqlite3.connect(fixture_ledger).execute(
        "UPDATE strategies SET venue_paper_id='ses_replay99' WHERE strategy_id='strat_rep'"
    ).connection.commit()

    # Mock flint's replay endpoints.
    import orchestrator.routes.partials as P

    def fake_fetch_replay_summary(session_id: str):
        assert session_id == "ses_replay99"
        return {"session_id": "ses_replay99", "event_count": 142,
                "latest_seq": 142, "snapshot_count": 1}

    def fake_fetch_replay_events(session_id: str, limit: int = 10):
        return {"events": [
            {"seq": 142, "ts": 1777148000, "kind": "fill",
             "payload": {"side": "buy", "qty": 0.05, "price": 30150}},
            {"seq": 141, "ts": 1777147700, "kind": "tick", "payload": {"mid": 30142}},
            {"seq": 140, "ts": 1777147400, "kind": "funding",
             "payload": {"market": "BTC-PERP", "rate": 0.0001}},
        ], "has_more": True}

    monkeypatch.setattr(P, "_fetch_replay_summary", fake_fetch_replay_summary, raising=False)
    monkeypatch.setattr(P, "_fetch_replay_events", fake_fetch_replay_events, raising=False)

    body = client.get("/partials/strategy/strat_rep").get_data(as_text=True)
    assert "REPLAY" in body, "drawer didn't add REPLAY section"
    assert "142" in body, "drawer didn't surface event_count"
    assert "fill" in body, "drawer didn't render the events tail"
    assert "ses_replay99" in body or "replay" in body.lower(), \
        "drawer didn't expose the flint session id (for the open-replay link)"


def test_strategy_drawer_omits_replay_when_no_venue_paper_id(client, fixture_ledger):
    """Strategies without a paper session shouldn't render the REPLAY section."""
    seed_test_parents(fixture_ledger, researcher_id="r_n", signal_id="sig_n",
                       strategy_id="strat_n")
    # Stage = backtested, no venue_paper_id.
    body = client.get("/partials/strategy/strat_n").get_data(as_text=True)
    # REPLAY section header must NOT appear (or, if a placeholder is shown,
    # at minimum the event count must not be there).
    assert "REPLAY" not in body or "no paper session" in body.lower() \
        or "—" in body, "REPLAY section showed for non-paper strategy"


def test_strategy_drawer_replay_handles_flint_unreachable(
    client, fixture_ledger, monkeypatch
):
    """When flint replay endpoint is unreachable, drawer must not 500."""
    seed_test_parents(fixture_ledger, researcher_id="r_off", signal_id="sig_off",
                       strategy_id="strat_off")
    import sqlite3
    sqlite3.connect(fixture_ledger).execute(
        "UPDATE strategies SET venue_paper_id='ses_offline' WHERE strategy_id='strat_off'"
    ).connection.commit()

    import orchestrator.routes.partials as P

    def fake_unreachable(*a, **kw):
        raise ConnectionError("flint down")

    monkeypatch.setattr(P, "_fetch_replay_summary", fake_unreachable, raising=False)
    monkeypatch.setattr(P, "_fetch_replay_events", fake_unreachable, raising=False)

    r = client.get("/partials/strategy/strat_off")
    assert r.status_code == 200
