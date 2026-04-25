"""Tests for venue allowlist enforcement in validate_signal_structure.

Verifies that universe.venues is required, must have exactly 1 entry,
and that entry must be in strategy_config.yaml#/venues/allowed and NOT
in #/venues/blocked.
"""
from __future__ import annotations

from datetime import datetime, timezone, timedelta

from orchestrator.validators import validate_signal_structure

# OOS end at least 180 days ago so OOS-gap check doesn't fire.
_OLD_END = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")


def _base_signal(**overrides) -> dict:
    s = {
        "signal_id": "sig_test12345678",
        "created_at": "2026-04-24T00:00:00Z",
        "researcher_id": "researcher_so",
        "asset_class": "crypto_perps",
        "universe": {
            "specification": "SOL-PERP on Hyperliquid",
            "instrument_count_estimate": 1,
            "venues": ["hyperliquid"],
        },
        "economic_hypothesis": {
            "claim": (
                "SOL perp funding z-score > 2 predicts 8h mean reversion on Hyperliquid "
                "due to overleveraged longs paying shorts at unsustainable rates."
            ),
            "mechanism": (
                "When funding spikes, longs are overextended vs spot. Market makers "
                "providing liquidity to longs accumulate short inventory and require "
                "compensation. Spikes resolve via retail capitulation or position-"
                "uneconomic-unwinds within 4-12 hours. Inventory risk + retail stickiness."
            ),
            "why_persists": (
                "Retail on Hyperliquid is sticky and arb capacity is bounded by "
                "orderbook depth. Capacity constraint, not information gap."
            ),
            "expected_capacity_usd": 2_000_000,
            "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (funding - mean_30d) / std_30d; signal = -sign(z) if |z|>2",
            "lookback_window": "30d",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_short",
        },
        "data_requirements": {
            "sources": ["Pyth", "Hyperliquid"],
            "history_required": "2y",
            "point_in_time": True,
            "survivorship_bias_handled": True,
        },
        "preliminary_stats": {
            "in_sample_sharpe": 1.8,
            "out_of_sample_sharpe": 1.4,
            "observations": 720,
            "sample_period": {"start": "2023-04-01", "end": _OLD_END},
            "max_drawdown_pct": -0.09,
            "turnover_annualized": 120.0,
            "regime_stability_notes": "stable across regimes tested",
        },
        "prior_art_check": {
            "related_signals_tried": 3,
            "academic_references": ["Fung & Hsieh (2001)"],
            "correlation_to_existing_book_estimate": 0.1,
        },
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }
    # Apply shallow overrides for top-level keys.
    for k, v in overrides.items():
        s[k] = v
    return s


def test_signal_with_hyperliquid_venue_passes():
    passed, fails = validate_signal_structure(_base_signal())
    assert passed, [(f.category, f.message) for f in fails]


def test_signal_with_drift_venue_rejected():
    bad = _base_signal()
    bad["universe"] = dict(bad["universe"], venues=["drift"])
    # drift is in the blocked list — schema allows it (it's a string) but
    # the strategy_config second-pass check rejects it.
    passed, fails = validate_signal_structure(bad)
    assert not passed
    assert any(
        "drift" in f.message and "blocked" in f.message
        for f in fails
    ), [f.message for f in fails]


def test_signal_missing_venues_rejected():
    bad = _base_signal()
    del bad["universe"]["venues"]
    # JSON schema now requires venues → caught at schema step.
    passed, fails = validate_signal_structure(bad)
    assert not passed
    assert any("venues" in f.message for f in fails), [f.message for f in fails]


def test_signal_with_two_venues_rejected():
    bad = _base_signal()
    bad["universe"] = dict(bad["universe"], venues=["hyperliquid", "binance"])
    # Schema has maxItems: 1 → caught at schema step ("too long" message).
    passed, fails = validate_signal_structure(bad)
    assert not passed
    # jsonschema reports maxItems violation as "is too long"; our second-pass
    # reports it as "expected exactly 1".  Accept either wording.
    combined = " ".join(f.message for f in fails)
    assert (
        "maxItems" in combined
        or "expected exactly 1" in combined
        or "too long" in combined
    ), [f.message for f in fails]


def test_signal_with_unknown_venue_rejected():
    bad = _base_signal()
    bad["universe"] = dict(bad["universe"], venues=["someunknownvenue"])
    passed, fails = validate_signal_structure(bad)
    assert not passed
    assert any("not in allowed list" in f.message for f in fails), [f.message for f in fails]
