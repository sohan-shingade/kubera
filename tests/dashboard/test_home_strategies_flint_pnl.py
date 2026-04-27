"""Bug-loop: home_strategies must show the same PnL as paper_book_summary.

Discovered 2026-04-25 from a screenshot — `PAPER · BOOK SUMMARY`
(reads flint via `_flint_paper_state`) showed strat_07efecc0 +$527 and
strat_cfecd46c +$268, while the `STRATEGIES` panel below it showed +0
for the same rows. Root cause: home_strategies SELECT-ed the kubera
ledger column `strategies.paper_pnl_usd`, which has been 0 since the
2026-04-25 ledger recovery (recovery doesn't backfill PnL — flint owns
it now).

Invariant: home_strategies pulls per-strategy PnL from the same
flint-backed source as the book-summary panel, joined back onto kubera
strategies via venue_paper_id.
"""
from __future__ import annotations

import sqlite3

from orchestrator.ledger import seed_test_parents


def test_home_strategies_renders_flint_pnl_not_stale_ledger_column(
    client, fixture_ledger, monkeypatch
):
    """A strategy whose flint session reports +$527 must show +527 in
    home_strategies even when its ledger column says 0."""
    seed_test_parents(fixture_ledger, researcher_id="r_pnl",
                      signal_id="sig_pnl", strategy_id="strat_07efecc0")
    sqlite3.connect(fixture_ledger).execute(
        "UPDATE strategies "
        "SET stage='paper_trading', venue_paper_id='07efecc0', "
        "    paper_pnl_usd=0 "  # the stale ledger value
        "WHERE strategy_id='strat_07efecc0'"
    ).connection.commit()

    # Make the flint-backed source the truth.
    fake_portfolio = {"active": 1, "equity": 11045.0, "pnl": 527.0,
                      "pnl_pct": 5.27, "_initial": 10000.0}
    fake_sessions = [{
        "strategy_id": "strat_07efecc0",
        "strategy_name": "BtcMondayWeekstartLong(Mon00UTC,H72h)",
        "stage": "paper_trading",
        "venue_paper_id": "07efecc0",
        "market": "BTC-PERP",
        "venue": "hyperliquid",
        "status": "live",
        "initial_capital_usd": 10000,
        "paper_pnl_usd": 527.0,
        "paper_sharpe": None,
        "paper_days_completed": 0,
        "started_at": 0,
    }]
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: (fake_portfolio, fake_sessions),
    )

    body = client.get("/partials/home_strategies").get_data(as_text=True)
    assert "strat_07efecc0" in body
    assert "+527" in body, \
        ("home_strategies still shows the stale ledger 0 instead of "
         "the +527 flint reports for this paper session")


def test_home_strategies_falls_back_to_ledger_when_no_flint_match(
    client, fixture_ledger, monkeypatch
):
    """If a strategy isn't in flint (e.g., backtested-only, or a stale
    venue_paper_id), fall back to the ledger row so we don't blank
    those strategies entirely."""
    seed_test_parents(fixture_ledger, researcher_id="r_off",
                      signal_id="sig_off", strategy_id="strat_offline_x")
    sqlite3.connect(fixture_ledger).execute(
        "UPDATE strategies SET stage='backtested', oos_sharpe=0.42 "
        "WHERE strategy_id='strat_offline_x'"
    ).connection.commit()
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: ({"active": 0, "equity": 0, "pnl": 0, "pnl_pct": 0, "_initial": 0}, []),
    )
    body = client.get("/partials/home_strategies").get_data(as_text=True)
    assert "strat_offline_x" in body, \
        "non-paper strategies dropped off home_strategies"
    assert "0.42" in body, "OOS column lost its ledger value"


def test_home_strategies_handles_flint_unreachable(client, fixture_ledger, monkeypatch):
    """Flint down → don't 500; render whatever the ledger has, with PnL
    columns degraded to dashes (since we can't trust the stale column)."""
    seed_test_parents(fixture_ledger, researcher_id="r_d",
                      signal_id="sig_d", strategy_id="strat_d")

    def boom():
        raise ConnectionError("flint down")
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state", boom,
    )
    r = client.get("/partials/home_strategies")
    assert r.status_code == 200
    assert "strat_d" in r.get_data(as_text=True)
