def test_kiosk_route_renders_without_chrome(client, fixture_ledger):
    body = client.get("/kiosk").get_data(as_text=True)
    # no main nav
    assert 'class="topnav"' not in body
    # all 6 base scenes present in DOM
    for scene in ["pipeline","approvals","sessions","paper-pnl","heartbeat","rejections"]:
        assert f'data-scene="{scene}"' in body
    # live-book scene only present when live_real non-empty; for empty fixture, absent
    assert 'data-scene="live-book"' not in body
