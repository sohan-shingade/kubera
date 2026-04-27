def test_palette_script_included(client, fixture_ledger):
    body = client.get("/").get_data(as_text=True)
    assert "/static/js/command-palette.js" in body
    assert "command-palette-stub" not in body
