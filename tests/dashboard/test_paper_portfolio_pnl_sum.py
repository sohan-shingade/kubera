"""Bug-loop regression: paper portfolio header must sum per-session PnL,
NOT pass through Flint's broken `total_pnl` field.

Discovered 2026-04-26 — paper page header showed TOTAL PNL $0 while the
strategy rows summed to +$780. Root cause: `_portfolio()` (consumed by
the htmx-polled paper_portfolio partial) read `p.get("pnl", 0.0)`
straight from `_flint_paper_state` which trusts Flint's portfolio
endpoint — and Flint's `total_pnl` has a known-broken aggregator that
returns 0 even when per_strategy values are non-zero. The route handler
(`paper()`) already worked around this; the polled partial did not, so
after the first 10 s the header swapped to a stale-zero.
"""
from __future__ import annotations


def test_portfolio_pnl_is_sum_of_sessions_not_flint_total(monkeypatch):
    """When Flint reports portfolio.pnl=0 but per-session PnL totals to
    +$780, _portfolio() must surface the sum, not the broken zero."""
    from orchestrator.routes import paper as paper_route

    fake_portfolio = {"active": 6, "equity": 60258.0, "pnl": 0.0,
                      "pnl_pct": 0.0, "_initial": 60000.0}
    fake_sessions = [
        {"venue_paper_id": "07efecc0", "paper_pnl_usd": 522.0,
         "initial_capital_usd": 10000, "status": "live"},
        {"venue_paper_id": "cfecd46c", "paper_pnl_usd": 268.0,
         "initial_capital_usd": 10000, "status": "live"},
        {"venue_paper_id": "x1", "paper_pnl_usd": -5.0,
         "initial_capital_usd": 10000, "status": "live"},
        {"venue_paper_id": "x2", "paper_pnl_usd": -5.0,
         "initial_capital_usd": 10000, "status": "live"},
    ]
    monkeypatch.setattr(
        "orchestrator.routes.partials._flint_paper_state",
        lambda: (fake_portfolio, fake_sessions),
    )

    out = paper_route._portfolio()
    expected = 522.0 + 268.0 - 5.0 - 5.0
    assert out["pnl"] == expected, (
        f"_portfolio() returned pnl={out['pnl']} — should be sum of "
        f"per-session PnL ({expected}); Flint's broken total_pnl=0 "
        "leaked through"
    )
    # Equity should be initial + recomputed pnl.
    assert out["equity"] == 60000.0 + expected
    # PnL pct: (780 / 60000) * 100 = 1.30
    assert abs(out["pnl_pct"] - (expected / 60000.0 * 100.0)) < 0.01
