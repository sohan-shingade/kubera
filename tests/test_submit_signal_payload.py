"""submit_signal must persist the full submission JSON to signals.payload
and the strategy code to signals.direct_code.

Why: drawer + paper page render hypothesis/mechanism/universe/construction
from signals.payload. If payload is NULL, descriptions don't show. The
on-disk signal.json is a fallback only — and not all submission paths
write artifacts (e.g. CLI submits without --signal-json-dir).

Regression: kubera-dashboard's orchestrator/__init__.py was missing the
payload+direct_code columns from the INSERT (kubera/orchestrator had
the fix; the dashboard copy drifted). New researchers (r_b0/b1/b2)
submitted via this path, all got NULL payload, drawer rendered nothing.
"""
from __future__ import annotations

from pathlib import Path


def _make_valid_signal(researcher_id: str, asset_class: str = "crypto_perps") -> dict:
    from datetime import datetime, timezone, timedelta
    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    return {
        "researcher_id": researcher_id,
        "asset_class": asset_class,
        "universe": {
            "specification": "BTC-PERP on Hyperliquid",
            "instrument_count_estimate": 1,
            "liquidity_filter": "24h volume > $300M",
        },
        "economic_hypothesis": {
            "claim": (
                "Test mechanism claim with enough words to satisfy structural validators. "
                "Spec requires concrete identification of forced-flow cohort, the friction "
                "they encounter, and the fade venue with capacity numbers attached."
            ),
            "mechanism": (
                "Test mechanism: when 24h log return on BTC-PERP exceeds +5%, retail momentum "
                "chasers pile in via Hyperliquid market orders. Wintermute, GSR, B2C2 fade "
                "from London/Tokyo books with $20-50M working capital each. Fade unwinds over "
                "next 6-12 hours as imbalance drains. Friction: Asia book ~30-40% of US depth."
            ),
            "why_persists": (
                "Capacity-bounded behavioral. Arb limited by orderbook depth + market maker "
                "warehouse risk budgets. Retail conviction flow is slow-moving counterparty."
            ),
            "expected_capacity_usd": 1_000_000,
            "expected_half_life_days": 60,
        },
        "signal_construction": {
            "formula": "log_ret_24h > 0.05 → BUY",
            "lookback_window": "24h",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_only",
            "transformations": ["log return 24h"],
        },
        "data_requirements": {"sources": ["Pyth"], "history_required": "1y",
                              "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {"in_sample_sharpe": 1.2, "out_of_sample_sharpe": 0.9,
                              "observations": 720,
                              "sample_period": {"start": "2023-04-01", "end": old_end},
                              "max_drawdown_pct": -0.07, "turnover_annualized": 30.0,
                              "regime_stability_notes": "stable across regimes"},
        "prior_art_check": {"related_signals_tried": 2, "academic_references": ["internal"],
                            "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 10000, "compute_seconds": 30},
    }


_VALID_STRATEGY_PY = """
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class TestPayloadStrat(Strategy):
    def __init__(self, lookback: int = 24):
        self.lookback = lookback

    @property
    def name(self) -> str:
        return f"TestPayloadStrat({self.lookback})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle, history, ctx=None):
        return Signal.HOLD
"""


def test_submit_signal_writes_payload_column(tmp_path: Path, monkeypatch) -> None:
    """signals.payload must contain the full submission JSON after submit_signal."""
    import importlib
    import json
    import sqlite3

    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    (firm_root / "signals").mkdir(parents=True)

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    from orchestrator import register_agent, submit_signal

    init_ledger(ledger_path)
    register_agent("researcher_payload_test", role="researcher", daily_signal_quota=10)

    signal = _make_valid_signal("researcher_payload_test")
    accepted, sig_id, failures = submit_signal(
        signal,
        strategy_py_content=_VALID_STRATEGY_PY,
    )
    assert accepted, f"submission failed: {failures}"

    conn = sqlite3.connect(ledger_path)
    row = conn.execute(
        "SELECT payload, direct_code FROM signals WHERE signal_id=?",
        (sig_id,),
    ).fetchone()
    conn.close()
    assert row is not None
    payload, direct_code = row
    assert payload, f"payload column is empty (got {payload!r}); drawer can't render hypothesis/mechanism"
    parsed = json.loads(payload)
    # Smoke: the payload roundtrips the key descriptive sections
    assert "economic_hypothesis" in parsed
    assert parsed["economic_hypothesis"]["mechanism"].startswith("Test mechanism")
    assert "signal_construction" in parsed
    assert "universe" in parsed
    assert direct_code, "direct_code column is empty; falls back forces tech to re-find strategy.py"
    assert "class TestPayloadStrat" in direct_code
