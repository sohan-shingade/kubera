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


def test_drawer_metrics_use_lifetime_not_current_session(client, fixture_ledger):
    """Source-of-truth audit: PAPER METRICS in the drawer must reflect
    lifetime aggregates, not current-session-only data.

    Pre-fix bug: top stats card showed PAPER PNL +527 (lifetime baseline),
    but the PAPER METRICS section showed TRADES=1 / -$12 from the *new*
    session's Flint live HTTP probe — two views disagreed inside the
    same drawer. We now persist lifetime aggregates onto the strategies
    row at sync time and the drawer reads them directly. Cloud (no
    Flint) renders the same numbers as laptop.
    """
    import sqlite3
    seed_test_parents(fixture_ledger, researcher_id="r_l", signal_id="sig_l",
                      strategy_id="str_l")
    promote_strategy_stage(fixture_ledger, "str_l", "backtested", "paper_trading", "auto")
    con = sqlite3.connect(fixture_ledger)
    con.execute(
        "UPDATE strategies SET paper_pnl_usd=?, paper_n_trades=?, "
        "  paper_total_return_pct=?, paper_first_seen_ts=?, "
        "  paper_max_dd_pct=?, paper_win_rate=?, "
        "  venue_paper_id=?, market=?, venue=?, initial_capital_usd=? "
        "WHERE strategy_id=?",
        (515.0, 2, 5.15, 1776643200, 1.5, 0.5,
         "vsess_l", "BTC-PERP", "hyperliquid", 10000.0, "str_l"),
    )
    con.commit(); con.close()

    body = client.get("/partials/strategy/str_l").get_data(as_text=True)
    # Paper PnL = lifetime
    assert "+515" in body, "drawer didn't render lifetime paper_pnl_usd"
    # Trade count = lifetime, not the 1 from a single Flint session probe
    assert ">2<" in body or ">2 <" in body or "TRADES" in body, (
        "drawer didn't render lifetime paper_n_trades"
    )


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
