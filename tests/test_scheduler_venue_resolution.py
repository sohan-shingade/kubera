"""Tests for _resolve_paper_config in orchestrator/scheduler.py.

Verifies that the helper reads defaults from strategy_config.yaml,
honours the signal-declared venue when it's allowed, and falls back
to the first allowed venue when the signal's venue is blocked/missing.
"""
from __future__ import annotations

from orchestrator.scheduler import _resolve_paper_config
from orchestrator import strategy_config as sc


def _base_signal(venues: list[str] | None = None) -> dict:
    u = {
        "specification": "SOL-PERP on Hyperliquid",
        "instrument_count_estimate": 1,
    }
    if venues is not None:
        u["venues"] = venues
    return {"universe": u}


def test_resolve_paper_config_uses_strategy_config_defaults():
    sc.load_config(force_reload=True)
    cfg = _resolve_paper_config(_base_signal(["hyperliquid"]), "http://127.0.0.1:8000")
    expected = sc.default_paper_config()
    assert cfg["initial_capital"] == expected["initial_capital"]
    assert cfg["max_position_size"] == expected["max_position_size"]
    assert cfg["kill_switch_pct"] == expected["kill_switch_pct"]


def test_resolve_paper_config_honours_allowed_signal_venue():
    sc.load_config(force_reload=True)
    cfg = _resolve_paper_config(_base_signal(["hyperliquid"]), "http://127.0.0.1:8000")
    assert cfg["venues"] == ["hyperliquid"]


def test_resolve_paper_config_falls_back_for_blocked_venue():
    sc.load_config(force_reload=True)
    # drift is blocked — should fall back to the first allowed venue
    cfg = _resolve_paper_config(_base_signal(["drift"]), "http://127.0.0.1:8000")
    assert cfg["venues"] == [sc.allowed_venues()[0]]
    assert "drift" not in cfg["venues"]


def test_resolve_paper_config_falls_back_for_missing_venues():
    sc.load_config(force_reload=True)
    cfg = _resolve_paper_config(_base_signal(None), "http://127.0.0.1:8000")
    assert cfg["venues"] == [sc.allowed_venues()[0]]


def test_resolve_paper_config_includes_market_and_api_base():
    sc.load_config(force_reload=True)
    cfg = _resolve_paper_config(_base_signal(["hyperliquid"]), "http://127.0.0.1:9999")
    assert cfg["market"] == "SOL-PERP"
    assert cfg["flint_api_base"] == "http://127.0.0.1:9999"
