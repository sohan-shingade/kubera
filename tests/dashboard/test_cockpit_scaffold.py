"""Cockpit scaffold — blueprint registers + a sentinel zone route returns 200."""


def test_cockpit_blueprint_registered(app):
    rules = {r.rule for r in app.url_map.iter_rules()}
    assert "/partials/cockpit/_ping" in rules, \
        "cockpit blueprint not registered (or missing _ping sentinel route)"


def test_cockpit_ping_returns_pong(client):
    r = client.get("/partials/cockpit/_ping")
    assert r.status_code == 200
    assert r.get_data(as_text=True).strip() == "pong"
