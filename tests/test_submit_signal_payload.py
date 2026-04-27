"""Bug-loop regression: submit_signal must populate signals.payload.

Discovered 2026-04-25: the signal drawer template references payload.universe,
payload.economic_hypothesis, payload.signal_construction, etc. — but
submit_signal() in orchestrator/__init__.py inserts a signals row WITHOUT
writing to the payload column. Result: every drawer rendered empty for the
hypothesis / universe / construction / prelim-stats sections, even on
freshly-submitted signals.

Invariant being restored: submit_signal(d) → signals.payload row contains the
JSON of d, so the drawer can render its rich content from the column without
needing the on-disk signal.json file (which gets cleaned up over time).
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

    # Researcher must exist for FK on signals.researcher_id.
    sqlite3.connect(ledger_path).execute(
        "INSERT INTO agents (agent_id, role, created_at, active, "
        "                     daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_alice','researcher','2026-04-25T00:00:00Z',1,500000,50)"
    ).connection.commit()
    return ledger_path, firm_root


def _well_specified_signal():
    """A submission that passes mechanical validation, so we can read the
    persisted payload back. Cribbed from smoke_test.py's good_signal."""
    return {
        "researcher_id": "researcher_alice",
        "asset_class": "solana_perps",
        "universe": {
            "specification": "SOL-PERP on Hyperliquid",
            "instrument_count_estimate": 1,
            "venues": ["hyperliquid"],
            "liquidity_filter": "24h perp volume > $50M on venue",
        },
        "economic_hypothesis": {
            "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price.",
            "mechanism": (
                "When perp funding spikes, longs are overextended; market makers "
                "providing liquidity to longs accumulate short inventory and require "
                "compensation via funding. Spikes resolve as liquidations or unwinds "
                "within 4-12 hours via inventory-risk compensation."
            ),
            "why_persists": (
                "Retail on Drift is sticky. Professional arbs exist but capacity is "
                "limited by orderbook depth (~$5M per side) and the 8-hour cycle."
            ),
            "expected_capacity_usd": 2_000_000,
            "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (current_funding - mean_30d_funding) / std_30d_funding",
            "lookback_window": "30d",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_short",
            "transformations": ["30d rolling z-score", "threshold at |z| > 2"],
        },
        "data_requirements": {
            "sources": ["Drift S3 CSVs"],
            "history_required": "2y",
            "point_in_time": True,
            "survivorship_bias_handled": True,
        },
        "preliminary_stats": {
            "in_sample_sharpe": 1.8,
            "out_of_sample_sharpe": 1.4,
            "observations": 720,
            "sample_period": {"start": "2023-04-01", "end": "2025-04-01"},
            "max_drawdown_pct": -0.09,
            "turnover_annualized": 120.0,
            "regime_stability_notes": "Sharpe degrades in low-vol but stays positive",
        },
        "prior_art_check": {
            "related_signals_tried": 3,
            "academic_references": ["Makarov/Schoar"],
            "correlation_to_existing_book_estimate": 0.1,
        },
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }


def test_submit_signal_persists_payload_column(fresh_orchestrator):
    """The full submission dict must round-trip through the payload column."""
    ledger_path, _ = fresh_orchestrator
    from orchestrator import submit_signal
    sig = _well_specified_signal()
    accepted, sig_id, _ = submit_signal(sig)
    assert accepted, "well-specified signal should pass mechanical validation"

    con = sqlite3.connect(ledger_path)
    con.row_factory = sqlite3.Row
    row = con.execute(
        "SELECT payload FROM signals WHERE signal_id=?", (sig_id,)
    ).fetchone()
    assert row is not None
    assert row["payload"], (
        "signals.payload was NOT populated — drawer cannot render hypothesis text. "
        "Fix: include payload=json.dumps(signal) in submit_signal's INSERT."
    )

    payload = json.loads(row["payload"])
    # Spot-check the bits the drawer reaches for.
    assert payload["universe"]["specification"] == "SOL-PERP on Hyperliquid"
    assert "Drift perp funding rates" in payload["economic_hypothesis"]["claim"]
    assert payload["signal_construction"]["formula"].startswith("z = ")
    assert payload["preliminary_stats"]["in_sample_sharpe"] == 1.8


def test_submit_signal_persists_payload_even_on_rejection(fresh_orchestrator):
    """Rejected signals must also keep their payload — that's exactly when
    the drawer needs it (to show the user WHY this submission was rejected,
    against what hypothesis)."""
    ledger_path, _ = fresh_orchestrator
    from orchestrator import submit_signal
    sig = _well_specified_signal()
    sig["economic_hypothesis"]["mechanism"] = "vague"  # below minLength → rejected
    accepted, sig_id, _ = submit_signal(sig)
    assert not accepted

    con = sqlite3.connect(ledger_path)
    row = con.execute(
        "SELECT payload, status FROM signals WHERE signal_id=?", (sig_id,)
    ).fetchone()
    assert row[1] == "rejected"
    assert row[0], "rejected signals must still carry payload — drawer needs it"
