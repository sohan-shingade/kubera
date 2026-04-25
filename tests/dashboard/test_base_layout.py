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

def test_status_strip_renders_above_nav(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert 'class="status-strip"' in body
    # All five labels present
    for label in ['paper', 'live cap', 'sess/hr', 'pending', 'halt']:
        assert f'>{label}<' in body
