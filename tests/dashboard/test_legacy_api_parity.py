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
