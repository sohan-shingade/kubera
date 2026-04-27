"""Bug-loop: scheduler's tech step must skip signals whose target market
data is stale, instead of letting tech run a backtest on stale candles.

Discovered 2026-04-25 while integrating flint v1.4.1 — flint exposes
GET /api/v1/data/freshness with per-market age. Today the scheduler
fires tech regardless, wasting tokens when the data is too old to
support the backtest window.

Invariant: scheduler.is_signal_market_fresh(signal, freshness_payload,
max_age_s) returns False when the signal's target market exceeds the
threshold for any data_type (candles or funding_rates).
"""
from __future__ import annotations

import pytest


def _payload(market: str, age_s: int):
    """Minimal freshness payload covering one market."""
    return {
        "freshness": [
            {"provider": "pyth", "market": market,
             "data_type": "candles", "last_sync_ts": 0, "age_s": age_s,
             "record_count": 1, "status": "ok", "error_msg": ""},
            {"provider": "multi_venue", "market": market,
             "data_type": "funding_rates", "last_sync_ts": 0, "age_s": age_s,
             "record_count": 1, "status": "ok", "error_msg": ""},
        ]
    }


def test_helper_exposed():
    """The scheduler must expose is_signal_market_fresh — the freshness gate."""
    from orchestrator import scheduler
    assert hasattr(scheduler, "is_signal_market_fresh")


def test_signal_for_fresh_market_passes():
    from orchestrator.scheduler import is_signal_market_fresh
    sig = {"universe": {"specification": "BTC-PERP on Hyperliquid"}}
    assert is_signal_market_fresh(sig, _payload("BTC-PERP", age_s=600), max_age_s=86400) is True


def test_signal_for_stale_market_blocked():
    from orchestrator.scheduler import is_signal_market_fresh
    sig = {"universe": {"specification": "BTC-PERP on Hyperliquid"}}
    # 200_000s ≈ 55 hours, well past any reasonable threshold
    assert is_signal_market_fresh(sig, _payload("BTC-PERP", age_s=200_000), max_age_s=86400) is False


def test_signal_for_market_not_in_payload_assumed_unknown_passes():
    """If flint reports nothing for the market, we don't auto-block — we
    might have local cached data that flint isn't tracking. Returning True
    keeps the existing dispatch behavior; the bug being fixed is only the
    'flint says X is stale' case."""
    from orchestrator.scheduler import is_signal_market_fresh
    sig = {"universe": {"specification": "OBSCURE-PERP on Hyperliquid"}}
    assert is_signal_market_fresh(sig, _payload("BTC-PERP", age_s=10), max_age_s=86400) is True


def test_one_data_type_stale_blocks_signal():
    """If candles are fresh but funding is stale (or vice versa), the
    signal should still be blocked — both feeds matter."""
    from orchestrator.scheduler import is_signal_market_fresh
    payload = {
        "freshness": [
            {"provider": "pyth", "market": "SOL-PERP",
             "data_type": "candles", "age_s": 60, "status": "ok"},
            {"provider": "multi_venue", "market": "SOL-PERP",
             "data_type": "funding_rates", "age_s": 200_000, "status": "ok"},
        ]
    }
    sig = {"universe": {"specification": "SOL-PERP funding mean reversion"}}
    assert is_signal_market_fresh(sig, payload, max_age_s=86400) is False


def test_real_run_tech_skips_stale_signal_and_does_not_call_bridge(
    tmp_path, monkeypatch
):
    """The integration: real_run_tech checks freshness before calling the
    bridge; stale signals end up in `failed` with reason='market_data_stale'
    and the bridge is never invoked for them."""
    import importlib
    import sqlite3
    import json
    from pathlib import Path

    # Set up an isolated ledger + firm.
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    (firm_root / "signals" / "sig_stale001").mkdir(parents=True)

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    ledger_mod.init_ledger(path=ledger_path, seed_rules=False)

    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)

    # One agent + one approved signal pointing at BTC-PERP, with strategy_py.
    sig_dir = firm_root / "signals" / "sig_stale001"
    signal = {
        "researcher_id": "researcher_so",
        "asset_class": "crypto_perps",
        "universe": {"specification": "BTC-PERP on Hyperliquid"},
        "signal_construction": {"formula": "z>2"},
    }
    (sig_dir / "signal.json").write_text(json.dumps(signal))
    (sig_dir / "strategy.py").write_text("# noop\n")

    con = sqlite3.connect(ledger_path)
    con.execute(
        "INSERT INTO agents (agent_id, role, created_at, active, "
        "                     daily_token_budget, daily_signal_quota) "
        "VALUES ('researcher_so','researcher','2026-04-25T00:00:00Z',1,500000,50)"
    )
    con.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "                       artifact_path, status, strategy_py_path) "
        "VALUES (?, ?, ?, ?, ?, 'approved', ?)",
        ("sig_stale001", "researcher_so", "2026-04-25T00:00:00Z", "crypto_perps",
         str(sig_dir / "signal.json"), str(sig_dir / "strategy.py")),
    )
    con.commit()
    con.close()

    # Mock freshness to say BTC-PERP is super stale.
    from orchestrator import scheduler
    monkeypatch.setattr(
        scheduler, "fetch_data_freshness",
        lambda **kw: {"freshness": [
            {"provider": "pyth", "market": "BTC-PERP",
             "data_type": "candles", "age_s": 999_999},
        ]},
    )

    # And spy on the bridge — it should NOT be called.
    bridge_called = {"count": 0}
    def fake_run_backtest(*a, **kw):
        bridge_called["count"] += 1
        raise AssertionError("bridge.run_backtest must not be called for stale signals")
    monkeypatch.setattr("orchestrator.flint_bridge.run_backtest", fake_run_backtest)

    result = scheduler.real_run_tech(max_signals_per_tick=5)

    assert bridge_called["count"] == 0, "freshness gate did not block tech bridge call"
    assert result["produced"] == []
    assert any(f["signal_id"] == "sig_stale001" for f in result["failed"]), \
        "stale signal must be reported in failed[]"
    reason = next(f["reason"] for f in result["failed"] if f["signal_id"] == "sig_stale001")
    assert "stale" in reason.lower(), f"reason should name staleness; got: {reason!r}"
