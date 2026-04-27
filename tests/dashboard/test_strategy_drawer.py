from orchestrator.ledger import promote_strategy_stage, insert_signal, seed_test_parents


def test_strategy_drawer_renders_detail_and_equity_seed(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="r_d1", signal_id="sig_d1", strategy_id="str_d1")
    promote_strategy_stage(fixture_ledger, "str_d1", "backtested", "backtested", "auto")
    body = client.get("/partials/strategy/str_d1").get_data(as_text=True)
    assert "str_d1" in body
    assert "equity-chart" in body  # canvas id; JS draws the curve
    assert "TRANSITIONS" in body   # history section


def test_signal_drawer_renders_reason_and_code(client, fixture_ledger):
    seed_test_parents(fixture_ledger, researcher_id="researcher_so")
    insert_signal(fixture_ledger, "sig_d1", "researcher_so",
                  {"title": "demo", "direct_code": "def on_candle(c,h,ctx): pass"})
    body = client.get("/partials/signal/sig_d1").get_data(as_text=True)
    assert "sig_d1" in body
    assert "def on_candle" in body
    assert "researcher_so" in body


def test_drawer_404_for_unknown_id(client, fixture_ledger):
    assert client.get("/partials/strategy/nope").status_code == 404
    assert client.get("/partials/signal/nope").status_code == 404


def test_drawer_paper_pnl_includes_baseline(client, fixture_ledger):
    """Lifetime PnL (baseline + current) must match what /paper renders.

    Regression: after restarting a risk_stopped session, strat_07efecc0
    showed +$527 in the paper list (which sums baseline + current) but
    +$0 in the drawer (which only read paper_pnl_usd). Two views of
    the same strategy disagreed.
    """
    import sqlite3
    seed_test_parents(fixture_ledger, researcher_id="r_x", signal_id="sig_x",
                      strategy_id="str_x")
    promote_strategy_stage(fixture_ledger, "str_x", "backtested", "paper_trading", "auto")
    con = sqlite3.connect(fixture_ledger)
    con.execute(
        "UPDATE strategies SET paper_pnl_baseline_usd=?, paper_pnl_usd=?, "
        "  venue_paper_id=?, market=?, venue=? WHERE strategy_id=?",
        (500.0, 0.0, "vsess", "BTC-PERP", "hyperliquid", "str_x"),
    )
    con.commit(); con.close()

    body = client.get("/partials/strategy/str_x").get_data(as_text=True)
    # Drawer should render lifetime PnL (+500), not raw $0 session PnL.
    assert "+500" in body, (
        "Drawer ignored paper_pnl_baseline_usd. PnL block:\n" +
        body[max(0, body.find("Paper PnL")):body.find("Paper PnL")+300]
    )
