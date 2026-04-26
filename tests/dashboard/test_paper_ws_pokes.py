"""Bug-loop: /paper page wires flint v1.4.0 WebSocket pokes so htmx
refreshes happen on real fill/tick events, not just every 10s.

Pattern: keep the htmx polling as fallback, but ALSO listen to WS events
from flint and trigger an immediate refresh when they fire. This makes
the UI feel live without giving up the polled-snapshot guarantee.

Invariants:
  - /paper page contains a paper-ws element naming flint base + session list
  - paper-strats and paper-port divs accept a custom event trigger so the
    JS module can poke them on WS event arrival
  - The page includes the new paper-ws.js module
"""
from __future__ import annotations

from orchestrator.ledger import seed_test_parents


def test_paper_page_includes_ws_module(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="r_ws", signal_id="sig_ws")
    body = client.get("/paper").get_data(as_text=True)
    assert "paper-ws.js" in body, \
        "/paper does not load the WebSocket-poke module"


def test_paper_page_exposes_ws_subscription_targets(client, fixture_ledger, monkeypatch):
    """The page must hand the JS module the list of flint paper session_ids
    to subscribe to (data-* attribute). Without this the module has no idea
    which sessions to open WS connections for.

    /paper reads flint as source-of-truth via _flint_paper_state(), so we
    monkeypatch that — venue_paper_id flows from flint's session_id.
    """
    import orchestrator.routes.paper as paper_mod
    fake_portfolio = {"active": 1, "equity": 10000.0, "pnl": 0.0,
                      "pnl_pct": 0.0, "_initial": 10000.0}
    fake_sessions = [{
        "strategy_id": "flint:ses_ws2", "strategy_name": "test",
        "stage": "paper_trading", "venue_paper_id": "ses_ws2",
        "market": "BTC-PERP", "venue": "hyperliquid", "status": "live",
        "initial_capital_usd": 10000, "paper_pnl_usd": 0,
        "paper_sharpe": None, "paper_days_completed": 0,
        "started_at": 0,
    }]
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: (fake_portfolio, fake_sessions),
    )
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_aggregate_equity_curve",
        lambda: [],
    )

    body = client.get("/paper").get_data(as_text=True)
    assert "data-ws-targets" in body or "data-flint-ws" in body, \
        "/paper has no element exposing WebSocket targets to JS"
    assert "ses_ws2" in body, \
        "the paper session id wasn't surfaced for WS subscription"


def test_paper_strats_div_accepts_ws_trigger(client, fixture_ledger):
    """The htmx polling triggers must include a custom event so the WS
    module can fire it directly: every 10s, flint-ws-poke."""
    seed_test_parents(fixture_ledger, researcher_id="r_ws3", signal_id="sig_ws3")
    body = client.get("/paper").get_data(as_text=True)
    # Either an htmx hx-trigger that includes our event, or a comment that
    # documents the event name so JS knows what to dispatch.
    assert "flint-ws-poke" in body or "flint-ws-tick" in body, \
        "/paper page does not declare the custom event the WS module dispatches"


def test_ws_status_indicator_present(client, fixture_ledger):
    """A small indicator (○ connecting / ● live / × offline) shows users
    whether the live overlay is working."""
    seed_test_parents(fixture_ledger, researcher_id="r_ws4", signal_id="sig_ws4")
    body = client.get("/paper").get_data(as_text=True)
    assert ("ws-status" in body or "WS LIVE" in body
            or 'id="paper-ws-status"' in body), \
        "/paper page lacks a WebSocket status indicator"
