"""P0.6 — typed researcher submit tool (orchestrator/agent_tools.py).

Tests-first (CLAUDE.md bug loop). The submit_signal tool is the SDK-facing
surface researchers call to file a submission. It MUST delegate to the existing
orchestrator.submit_signal path (no duplicated validation) and report
accepted/rejected + reasons back to the model.

These run against a temp ledger; the production firm/ledger.db is never touched.
"""
from __future__ import annotations

import asyncio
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
        "VALUES ('researcher_alice','researcher','2026-06-11T00:00:00Z',1,500000,50)"
    ).connection.commit()
    return ledger_path, firm_root


def _well_specified_signal():
    """Mirrors tests/test_submit_signal_payload.py's good signal — passes
    mechanical validation, so the tool reports accepted."""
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


def _call_tool(tool_obj, args: dict) -> dict:
    """Invoke an @tool-decorated SDK tool's handler and return its result dict."""
    handler = getattr(tool_obj, "handler", None) or tool_obj
    return asyncio.run(handler(args))


def test_submit_tool_delegates_accepted_path(fresh_orchestrator):
    ledger_path, _ = fresh_orchestrator
    agent_tools = importlib.import_module("orchestrator.agent_tools")

    out = _call_tool(agent_tools.submit_signal_tool, {"signal": _well_specified_signal()})
    text = out["content"][0]["text"].lower()
    assert "accept" in text, f"expected accepted report, got: {text}"

    # Round-trip: a real signal row landed and reached under_review.
    con = sqlite3.connect(ledger_path)
    row = con.execute(
        "SELECT status FROM signals WHERE researcher_id='researcher_alice'"
    ).fetchone()
    assert row is not None and row[0] == "under_review"


def test_submit_tool_delegates_rejected_path(fresh_orchestrator):
    ledger_path, _ = fresh_orchestrator
    agent_tools = importlib.import_module("orchestrator.agent_tools")

    bad = _well_specified_signal()
    bad["economic_hypothesis"]["mechanism"] = "vague"  # below minLength -> rejected
    out = _call_tool(agent_tools.submit_signal_tool, {"signal": bad})
    text = out["content"][0]["text"].lower()
    assert "reject" in text, f"expected rejected report, got: {text}"

    con = sqlite3.connect(ledger_path)
    row = con.execute(
        "SELECT status FROM signals WHERE researcher_id='researcher_alice'"
    ).fetchone()
    assert row is not None and row[0] == "rejected"


def test_build_researcher_mcp_server_wraps_tool(fresh_orchestrator):
    agent_tools = importlib.import_module("orchestrator.agent_tools")
    server = agent_tools.build_researcher_mcp_server()
    # create_sdk_mcp_server returns an McpSdkServerConfig (a dict-like config).
    assert server is not None


def test_submit_tool_schema_embeds_authoritative_signal_schema():
    """Regression (2026-06-12): model was rejected field-by-field because the
    tool schema described `signal` as a bare object. The tool schema must embed
    schemas/signal.schema.json (same file the validator uses — no drift)."""
    from orchestrator.agent_tools import _SUBMIT_SCHEMA
    sig = _SUBMIT_SCHEMA["properties"]["signal"]
    assert sig.get("type") == "object"
    assert "economic_hypothesis" in sig.get("properties", {})
    assert "universe" in sig.get("required", [])
    assert "economic_hypothesis" in sig.get("required", [])
