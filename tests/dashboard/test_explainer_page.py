def test_explainer_has_all_sections(client, fixture_ledger):
    body = client.get("/explainer").get_data(as_text=True)
    for section in ["WHAT IS KUBERA","AGENTS","PIPELINE","PROMOTION RULES","KILL SWITCH","LEDGER"]:
        assert section in body
    # every agent type portrayed
    for role in ["researcher","qsd","tech","qt","human"]:
        assert role in body.lower()
    # pipeline flow visible
    assert "data-stage=\"live_real\"" in body
