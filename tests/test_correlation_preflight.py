"""Bug-loop: orchestrator computes correlation-to-paper-book at submission
time so QSD has an objective measure, not just the researcher's self-report.

Today the QSD agent reads `payload.prior_art_check.correlation_to_existing_book_estimate`
verbatim from the researcher. Researchers under-report the figure; we
have no second source. Flint v1.4.x exposes
GET /api/v1/data/correlation — we can compute the truth ourselves.

Invariant: a freshly-submitted signal carries
`payload.correlation_to_paper_book_computed = {market_x_market: float, ...}`
populated from flint's correlation endpoint, with the max correlation also
stored as a top-level scalar for cheap downstream access.
"""
from __future__ import annotations

import importlib
import json
import sqlite3

import pytest


@pytest.fixture
def fresh_orchestrator(tmp_path, monkeypatch):
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)

    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)

    ledger_mod.init_ledger(path=ledger_path, seed_rules=False)
    sqlite3.connect(ledger_path).execute(
        "INSERT INTO agents (agent_id, role, created_at, active, "
        "                     daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50)"
    ).connection.commit()
    return ledger_path, firm_root


def _well_specified_signal(market: str = "BTC-PERP"):
    return {
        "researcher_id": "researcher_so",
        "asset_class": "crypto_perps",
        "universe": {
            "specification": f"{market} on Hyperliquid",
            "instrument_count_estimate": 1,
            "venues": ["hyperliquid"],
            "liquidity_filter": "24h volume > $50M",
        },
        "economic_hypothesis": {
            "claim": "Funding rate above 95th percentile predicts 8-hour mean-reversion of mark price.",
            "mechanism": (
                "When perp funding spikes, longs get squeezed within 4-12 hours via "
                "either spot pullback or unwind. Inventory-risk compensation drives "
                "the convergence."
            ),
            "why_persists": "Retail is sticky on these venues; arbs are capacity-limited.",
            "expected_capacity_usd": 2_000_000,
            "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (funding - mean_30d)/std_30d; signal=-sign(z) if |z|>2",
            "lookback_window": "30d",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_short",
            "transformations": ["30d z-score"],
        },
        "data_requirements": {
            "sources": ["Hyperliquid funding"],
            "history_required": "1y",
            "point_in_time": True,
            "survivorship_bias_handled": True,
        },
        "preliminary_stats": {
            "in_sample_sharpe": 1.6, "out_of_sample_sharpe": 1.1,
            "observations": 720,
            "sample_period": {"start": "2024-04-01", "end": "2025-04-01"},
            "max_drawdown_pct": -0.10, "turnover_annualized": 80.0,
            "regime_stability_notes": "stable",
        },
        "prior_art_check": {
            "related_signals_tried": 1,
            "academic_references": ["BitMEX 2023"],
            "correlation_to_existing_book_estimate": 0.05,
        },
        "cost_budget": {"tokens_used": 14000, "compute_seconds": 50},
    }


def test_correlation_helper_exposed():
    """orchestrator must expose compute_correlation_to_paper_book."""
    from orchestrator import scheduler
    assert hasattr(scheduler, "compute_correlation_to_paper_book")


def test_correlation_helper_returns_max_against_book(monkeypatch):
    """Given a new market and a paper book, helper returns the max
    correlation in the matrix flint returns."""
    from orchestrator import scheduler

    def fake_fetch(markets, **kw):
        # Pretend BTC↔ETH=0.9, BTC↔SOL=0.7, ETH↔SOL=0.5
        m = {
            "BTC-PERP": {"BTC-PERP": 1.0, "ETH-PERP": 0.9, "SOL-PERP": 0.7},
            "ETH-PERP": {"BTC-PERP": 0.9, "ETH-PERP": 1.0, "SOL-PERP": 0.5},
            "SOL-PERP": {"BTC-PERP": 0.7, "ETH-PERP": 0.5, "SOL-PERP": 1.0},
        }
        return {"markets": list(markets), "matrix": m}

    monkeypatch.setattr(scheduler, "fetch_correlation_matrix", fake_fetch)
    result = scheduler.compute_correlation_to_paper_book(
        new_market="BTC-PERP",
        book_markets=["ETH-PERP", "SOL-PERP"],
    )
    assert result is not None
    # Max(BTC↔ETH=0.9, BTC↔SOL=0.7) = 0.9
    assert abs(result["max"] - 0.9) < 1e-9
    assert result["per_market"]["ETH-PERP"] == 0.9
    assert result["per_market"]["SOL-PERP"] == 0.7


def test_correlation_helper_handles_empty_book(monkeypatch):
    """Empty paper book → result is None (no comparison possible)."""
    from orchestrator import scheduler
    result = scheduler.compute_correlation_to_paper_book(
        new_market="BTC-PERP", book_markets=[]
    )
    assert result is None


def test_correlation_helper_handles_flint_unreachable(monkeypatch):
    """Flint down → helper returns None, doesn't raise. The caller
    skips writing the field rather than blocking submission on infra."""
    from orchestrator import scheduler
    monkeypatch.setattr(scheduler, "fetch_correlation_matrix",
                         lambda markets, **kw: None)
    result = scheduler.compute_correlation_to_paper_book(
        new_market="BTC-PERP", book_markets=["ETH-PERP"]
    )
    assert result is None


def test_submit_signal_populates_correlation_when_book_nonempty(
    fresh_orchestrator, monkeypatch
):
    """End-to-end: with a paper book and flint reachable, submit_signal
    stores the computed correlation in signals.payload."""
    ledger_path, firm_root = fresh_orchestrator

    # Seed a paper-trading strategy so the book has ETH-PERP in it.
    con = sqlite3.connect(ledger_path)
    con.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, "
        "                       asset_class, artifact_path, status, payload) "
        "VALUES ('sig_existing','researcher_so','2026-04-24T00:00:00Z',"
        "        'crypto_perps','/tmp/x.json','approved',?)",
        (json.dumps({"universe": {"specification": "ETH-PERP on Hyperliquid"}}),)
    )
    con.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "                         created_at, artifact_path) "
        "VALUES ('strat_existing','sig_existing','paper_trading',"
        "        '2026-04-24T00:00:00Z','/tmp/s.py')"
    )
    con.commit()
    con.close()

    # Mock flint's correlation endpoint.
    from orchestrator import scheduler
    def fake_fetch(markets, **kw):
        return {"markets": list(markets), "matrix": {
            "BTC-PERP": {"BTC-PERP": 1.0, "ETH-PERP": 0.85},
            "ETH-PERP": {"BTC-PERP": 0.85, "ETH-PERP": 1.0},
        }}
    monkeypatch.setattr(scheduler, "fetch_correlation_matrix", fake_fetch)

    from orchestrator import submit_signal
    accepted, sig_id, _ = submit_signal(_well_specified_signal("BTC-PERP"))
    assert accepted

    con = sqlite3.connect(ledger_path)
    payload_raw = con.execute(
        "SELECT payload FROM signals WHERE signal_id=?", (sig_id,)
    ).fetchone()[0]
    payload = json.loads(payload_raw)
    cor = payload.get("correlation_to_paper_book_computed")
    assert cor is not None, \
        "submit_signal did not write correlation_to_paper_book_computed into payload"
    assert cor.get("max") and abs(cor["max"] - 0.85) < 1e-9
    assert "ETH-PERP" in cor.get("per_market", {})
