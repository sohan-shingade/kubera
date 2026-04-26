"""Bug-loop: signal drawer surfaces preliminary stats and construction
fields with the schema submit_signal actually persists.

Found 2026-04-26 — drawer for sig_5fc749d277e2 showed empty PRELIMINARY
STATS + SIGNAL CONSTRUCTION sections even though the payload has full
in_sample_sharpe / out_of_sample_sharpe / turnover_annualized /
max_drawdown_pct / observations / formula / lookback_window / etc. Root
cause: drawer template looks for `ps.oos_sharpe`, `ps.sample_size`,
`sc.signal_logic`, `sc.trigger_conditions` — none of which the writer
populates. Field-name skew between template and producer.

Invariant: a signal whose payload follows the well-specified schema
renders IS Sharpe, OOS Sharpe, Turnover, MaxDD, Observations, plus the
construction formula + lookback + rebalance frequency.
"""
from __future__ import annotations

import json
import sqlite3

from orchestrator.ledger import seed_test_parents


_PAYLOAD = {
    "universe": {"specification": "BTC-PERP on Hyperliquid", "venues": ["hyperliquid"]},
    "economic_hypothesis": {
        "mechanism": "test mechanism",
        "persistence": "8h cycle",
    },
    "preliminary_stats": {
        "in_sample_sharpe": 0.41,
        "out_of_sample_sharpe": 0.6379,
        "observations": 17880,
        "sample_period": {"start": "2024-01-01", "end": "2026-01-15"},
        "max_drawdown_pct": -9.605,
        "turnover_annualized": 10.61,
        "regime_stability_notes": "stable",
    },
    "signal_construction": {
        "formula": "z_t = (funding_t - mu)/sigma; LONG if z<=-2",
        "lookback_window": "336h",
        "rebalance_frequency": "event_driven",
        "signal_direction": "long_only",
        "transformations": ["24h_smoothing", "336h_zscore"],
    },
}


def _seed_signal(ledger_path, sig_id="sig_metrics01", payload=None):
    seed_test_parents(ledger_path, researcher_id="r_m", signal_id=sig_id)
    sqlite3.connect(ledger_path).execute(
        "UPDATE signals SET payload=? WHERE signal_id=?",
        (json.dumps(payload or _PAYLOAD), sig_id),
    ).connection.commit()
    return sig_id


def test_drawer_shows_in_sample_sharpe(client, fixture_ledger):
    sig_id = _seed_signal(fixture_ledger)
    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    # accept either "0.41" or formatted variants
    assert "0.41" in body, "IS Sharpe not surfaced"


def test_drawer_shows_oos_sharpe(client, fixture_ledger):
    sig_id = _seed_signal(fixture_ledger)
    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    assert "0.64" in body or "0.6379" in body, "OOS Sharpe not surfaced"


def test_drawer_shows_turnover(client, fixture_ledger):
    sig_id = _seed_signal(fixture_ledger)
    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    assert "10.6" in body, "turnover_annualized not surfaced"


def test_drawer_shows_max_drawdown(client, fixture_ledger):
    sig_id = _seed_signal(fixture_ledger)
    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    # MaxDD label or the value
    assert ("-9.6" in body or "9.61" in body or "MaxDD" in body), \
        "max_drawdown_pct not surfaced"


def test_drawer_shows_observations(client, fixture_ledger):
    sig_id = _seed_signal(fixture_ledger)
    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    assert "17880" in body or "17,880" in body, "observations N not surfaced"


def test_drawer_shows_construction_formula(client, fixture_ledger):
    sig_id = _seed_signal(fixture_ledger)
    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    assert "z_t = (funding_t" in body, "construction formula not surfaced"


def test_drawer_shows_lookback_and_rebalance(client, fixture_ledger):
    sig_id = _seed_signal(fixture_ledger)
    body = client.get(f"/partials/signal/{sig_id}").get_data(as_text=True)
    assert "336h" in body, "lookback_window not surfaced"
    assert "event_driven" in body, "rebalance_frequency not surfaced"


def test_drawer_strategy_metrics_when_child_strategy_exists(
    client, fixture_ledger, monkeypatch
):
    """If this signal spawned a strategy, surface the strategy's actual
    backtest oos_sharpe + walk_forward + paper_pnl as a separate
    'STRATEGY METRICS' section."""
    seed_test_parents(fixture_ledger, researcher_id="r_str", signal_id="sig_str",
                      strategy_id="strat_str")
    sqlite3.connect(fixture_ledger).execute(
        "UPDATE strategies SET oos_sharpe=1.23, walk_forward_sharpe=0.95, "
        "paper_pnl_usd=527 WHERE strategy_id='strat_str'"
    ).connection.commit()
    body = client.get("/partials/signal/sig_str").get_data(as_text=True)
    assert ("1.23" in body), "strategy oos_sharpe not surfaced"
    assert ("0.95" in body), "strategy walk_forward_sharpe not surfaced"
