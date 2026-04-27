def test_paper_page_shows_portfolio_hero_and_table(client, fixture_ledger):
    body = client.get("/paper").get_data(as_text=True)
    for label in ["PAPER PORTFOLIO", "active strategies", "total equity", "total PnL", "PnL %"]:
        assert label in body
    assert "PAPER STRATEGIES" in body
    assert "KILLED SESSIONS" in body
    assert "paper-pnl-chart" in body  # canvas id


def test_paper_partials_respond(client, fixture_ledger):
    for name in ["paper_portfolio", "paper_strategies", "killed_sessions"]:
        assert client.get(f"/partials/{name}").status_code == 200
