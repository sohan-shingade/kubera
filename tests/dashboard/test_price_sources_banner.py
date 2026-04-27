"""Bug-loop: price-sources banner reads flint v1.4.1 /api/v1/system/price-sources
and renders source health on /agents.

Invariant: a partial route fetches the endpoint, parses the source list,
and the rendered fragment names every source with a status dot whose
data-state reflects health. /agents includes this fragment.
"""
from __future__ import annotations

import json
import time


def _sample_payload():
    """Build the payload at call time so 'last_success_ts' is fresh
    relative to the test run (otherwise it ages into 'stale')."""
    now = time.time()
    return {
        "sources": [
            {"name": "hyperliquid", "last_success_ts": now - 5,
             "last_error": None, "success_count": 42, "error_count": 0},
            {"name": "drift_dlob", "last_success_ts": None,
             "last_error": "503", "success_count": 0, "error_count": 7},
            {"name": "duckdb_cache", "last_success_ts": None,
             "last_error": None, "success_count": 0, "error_count": 0},
        ],
        "running": True,
        "tracked_markets": ["SOL-PERP", "BTC-PERP", "ETH-PERP"],
    }


def test_partials_price_sources_renders_each_source(client, monkeypatch):
    """The partial fetches flint and renders one row per source with a
    status dot reflecting its health."""
    import orchestrator.routes.partials as P

    # Mock the HTTP fetch so we don't depend on flint being up in CI.
    def fake_fetch():
        return _sample_payload()
    monkeypatch.setattr(P, "_fetch_price_sources", fake_fetch, raising=False)

    body = client.get("/partials/price_sources").get_data(as_text=True)
    assert "hyperliquid" in body
    assert "drift_dlob" in body
    assert "duckdb_cache" in body
    # Hyperliquid is healthy → green dot
    assert 'data-state="active"' in body
    # Drift errored → degraded dot
    assert 'data-state="error"' in body or 'data-state="killed"' in body
    # Tracked markets shown
    assert "SOL-PERP" in body or "BTC-PERP" in body


def test_partials_price_sources_handles_flint_unreachable(client, monkeypatch):
    """When flint is down, the partial degrades cleanly — doesn't 500."""
    import orchestrator.routes.partials as P

    def fake_fetch():
        raise ConnectionError("flint unreachable")
    monkeypatch.setattr(P, "_fetch_price_sources", fake_fetch, raising=False)

    r = client.get("/partials/price_sources")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    # Some "offline" / "unreachable" indicator must be visible
    assert "offline" in body.lower() or "unreachable" in body.lower() \
        or "—" in body, "no offline indicator when flint is unreachable"


def test_agents_page_includes_price_sources_banner(client, fixture_ledger):
    """The /agents page must wire the banner so the user sees it."""
    body = client.get("/agents").get_data(as_text=True)
    # Either inlined or pulled in via hx-get
    assert "/partials/price_sources" in body or "DATA SOURCES" in body, \
        "/agents does not embed the price-sources banner"
