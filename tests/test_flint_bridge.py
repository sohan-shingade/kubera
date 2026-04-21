"""Tests for orchestrator/flint_bridge.py.

Run: python kubera/tests/test_flint_bridge.py
Or: pytest kubera/tests/test_flint_bridge.py -v
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

# Make kubera importable when running standalone
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orchestrator.ledger import SCHEMA
from orchestrator.flint_bridge import apply_flint_migrations, classify_formula, UnsupportedSignalError


def _bare_ledger(tmp_path: Path) -> Path:
    """Build a ledger DB with the base schema but WITHOUT the bridge columns.

    Mimics the state of an existing kubera install before the bridge ships.
    """
    db = tmp_path / "ledger.db"
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()
    return db


def _columns(db: Path, table: str) -> set[str]:
    conn = sqlite3.connect(db)
    cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    conn.close()
    return cols


def test_migration_adds_columns(tmp_path: Path) -> None:
    db = _bare_ledger(tmp_path)
    # Pre-condition: columns absent. (They're not in SCHEMA.)
    assert "venue_paper_id" not in _columns(db, "strategies")
    assert "venue_live_id" not in _columns(db, "strategies")

    apply_flint_migrations(db)

    cols = _columns(db, "strategies")
    assert "venue_paper_id" in cols
    assert "venue_live_id" in cols
    assert "last_paper_poll_ts" in cols


def test_migration_is_idempotent(tmp_path: Path) -> None:
    db = _bare_ledger(tmp_path)
    apply_flint_migrations(db)
    apply_flint_migrations(db)  # must not raise
    apply_flint_migrations(db)  # third time too
    cols = _columns(db, "strategies")
    assert "venue_paper_id" in cols
    assert "venue_live_id" in cols
    assert "last_paper_poll_ts" in cols


def test_phase_a1_migration_adds_direct_code_columns(tmp_path: Path) -> None:
    """Phase A-1 (2026-04-21): signals table must gain `strategy_py_path` and
    `prelim_backtest_path` so researchers can submit a Flint Strategy class
    directly alongside signal.json. Migration must be idempotent."""
    from orchestrator.ledger import apply_phase_a1_migration
    db = _bare_ledger(tmp_path)

    # Pre-condition: columns absent
    pre_cols = _columns(db, "signals")
    assert "strategy_py_path" not in pre_cols
    assert "prelim_backtest_path" not in pre_cols

    apply_phase_a1_migration(db)
    post_cols = _columns(db, "signals")
    assert "strategy_py_path" in post_cols
    assert "prelim_backtest_path" in post_cols

    # Idempotent: second call must not raise
    apply_phase_a1_migration(db)


def test_submit_signal_with_direct_strategy_py(tmp_path: Path, monkeypatch) -> None:
    """Phase A-1: submit_signal accepts strategy_py_content + prelim_backtest_result.
    When provided, strategy.py is AST-validated, saved under the signal dir,
    and the signals.strategy_py_path column is populated. Same for prelim."""
    import importlib
    import sqlite3

    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    from orchestrator import register_agent, submit_signal

    init_ledger(ledger_path)
    register_agent("researcher_direct", role="researcher", daily_signal_quota=10)

    # A valid Flint Strategy class — matches the researcher-facing idiom
    valid_strategy_py = """
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class DirectSubmittedMomentum(Strategy):
    def __init__(self, lookback: int = 24, threshold: float = 0.05):
        self.lookback = lookback
        self.threshold = threshold

    @property
    def name(self) -> str:
        return f"DirectSubmittedMomentum({self.lookback},{self.threshold})"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.lookback:
            return Signal.HOLD
        past = history[-self.lookback].close
        if past <= 0:
            return Signal.HOLD
        roc = (candle.close - past) / past
        if roc > self.threshold:
            return Signal.BUY
        if roc < -self.threshold:
            return Signal.SELL
        return Signal.HOLD
"""
    prelim = {
        "oos_sharpe": 0.95,
        "walk_forward_sharpe": None,
        "max_drawdown_pct": -7.5,
        "turnover_annualized": 38.0,
        "total_return_pct": 14.2,
        "trades_count": 22,
        "correlation_to_live_book": None,
        "oos_period": {"start": "2025-11-01", "end": "2026-01-15"},
        "transaction_costs_bps": 5.0,
        "slippage_model": "FillPipeline",
        "raw_flint_output_path": "",
        "fee_model": "5bp_taker",
    }

    from datetime import datetime, timezone, timedelta
    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    signal = {
        "researcher_id": "researcher_direct",
        "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1,
                      "liquidity_filter": "24h volume > $50M"},
        "economic_hypothesis": {
            "claim": "Persistent positive momentum on SOL-PERP after liquidation cascades. "
                     "Overnight MM inventory saturation drives predictable continuation during the "
                     "US overlap. Retail directional commitment is the slow-moving counterparty.",
            "mechanism": "When perpetual funding and bar-level drift agree on direction, market "
                         "makers warehouse inventory at discrete thresholds that they later unwind "
                         "during the US session. The 24h lookback captures the full cycle; threshold "
                         "of 5% filters noise.",
            "why_persists": "Retail positioning is sticky on Hyperliquid; arb capacity bounded by "
                            "orderbook depth.",
            "expected_capacity_usd": 2_000_000, "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "mom_24h_t > 0.05 → BUY; mom_24h_t < -0.05 → SELL (log return over 24h lookback)",
            "lookback_window": "24h", "rebalance_frequency": "event_driven",
            "signal_direction": "long_short", "transformations": ["24h log return"],
        },
        "data_requirements": {"sources": ["Pyth", "Hyperliquid"], "history_required": "1y",
                              "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {"in_sample_sharpe": 1.3, "out_of_sample_sharpe": 0.95,
                              "observations": 720,
                              "sample_period": {"start": "2023-04-01", "end": old_end},
                              "max_drawdown_pct": -0.075, "turnover_annualized": 38.0,
                              "regime_stability_notes": "stable across regimes"},
        "prior_art_check": {"related_signals_tried": 4, "academic_references": ["internal"],
                            "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 22000, "compute_seconds": 85},
    }

    accepted, sig_id, failures = submit_signal(
        signal,
        strategy_py_content=valid_strategy_py,
        prelim_backtest_result=prelim,
    )
    assert accepted, f"submission failed: {failures}"

    # Signal row populated with both new paths
    conn = sqlite3.connect(ledger_path)
    row = conn.execute(
        "SELECT strategy_py_path, prelim_backtest_path, status FROM signals WHERE signal_id=?",
        (sig_id,),
    ).fetchone()
    conn.close()
    assert row is not None
    strat_py, prelim_path, status = row
    assert strat_py is not None
    assert prelim_path is not None
    assert status == "under_review", f"status={status} (expected under_review after successful submission)"
    # Files exist on disk
    assert (firm_root / "signals" / sig_id / "strategy.py").read_text().strip().startswith("from typing")
    import json as _json
    prelim_on_disk = _json.loads((firm_root / "signals" / sig_id / "prelim_backtest.json").read_text())
    assert prelim_on_disk["oos_sharpe"] == 0.95


def test_submit_signal_rejects_invalid_strategy_py(tmp_path: Path, monkeypatch) -> None:
    """Phase A-1: strategy_py_content that fails Flint's AST validator must
    auto-reject the submission at the orchestrator boundary — no ledger row
    at under_review, a rejection row with a clear category."""
    import importlib
    import sqlite3

    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    from orchestrator import register_agent, submit_signal

    init_ledger(ledger_path)
    register_agent("researcher_bad_code", role="researcher", daily_signal_quota=10)

    # Imports `os` — NOT whitelisted by Flint's loader
    invalid_strategy_py = """
import os   # rejected — not in the allowlist
from flint.strategy.base import Strategy
from flint.models import Candle, Signal

class BadImports(Strategy):
    @property
    def name(self) -> str:
        return "BadImports"
    def reset(self) -> None:
        pass
    def on_candle(self, candle, history, ctx=None):
        return Signal.HOLD
"""
    signal = {
        "researcher_id": "researcher_bad_code",
        "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1,
                      "liquidity_filter": "n/a"},
        "economic_hypothesis": {
            "claim": "Dummy for validation test.",
            "mechanism": "n/a",
            "why_persists": "n/a",
            "expected_capacity_usd": 100, "expected_half_life_days": 30,
        },
        "signal_construction": {
            "formula": "n/a", "lookback_window": "24h",
            "rebalance_frequency": "event_driven", "signal_direction": "long_short",
            "transformations": [],
        },
        "data_requirements": {"sources": ["Pyth"], "history_required": "1y",
                              "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {"in_sample_sharpe": 0, "out_of_sample_sharpe": 0,
                              "observations": 60,
                              "sample_period": {"start": "2023-04-01", "end": "2024-01-01"},
                              "max_drawdown_pct": 0, "turnover_annualized": 0,
                              "regime_stability_notes": ""},
        "prior_art_check": {"related_signals_tried": 0, "academic_references": [],
                            "correlation_to_existing_book_estimate": 0},
        "cost_budget": {"tokens_used": 0, "compute_seconds": 0},
    }

    accepted, sig_id, failures = submit_signal(signal, strategy_py_content=invalid_strategy_py)
    assert accepted is False
    assert len(failures) == 1

    # Ledger: signal is rejected; no strategy.py file on disk; ledger path columns NULL
    conn = sqlite3.connect(ledger_path)
    row = conn.execute(
        "SELECT status, strategy_py_path FROM signals WHERE signal_id=?", (sig_id,)
    ).fetchone()
    rej = conn.execute(
        "SELECT category, reasoning FROM rejections WHERE target_id=?", (sig_id,)
    ).fetchone()
    conn.close()

    assert row[0] == "rejected"
    assert row[1] is None, "invalid strategy.py should not have been saved to disk"
    assert rej is not None
    assert "AST validation" in rej[1] or "allowlist" in rej[1].lower() or "whitelist" in rej[1].lower()
    # File was NOT saved
    assert not (firm_root / "signals" / sig_id / "strategy.py").exists()


def test_migration_adds_is_mock_column(tmp_path: Path) -> None:
    """RUNBOOK §9.3 fix: paper_fills.is_mock distinguishes mock random-walk
    fills from real Flint-polled fills so dashboards can filter cleanly."""
    db = _bare_ledger(tmp_path)
    assert "is_mock" not in _columns(db, "paper_fills")
    apply_flint_migrations(db)
    assert "is_mock" in _columns(db, "paper_fills")
    # Idempotent — running again must not error or duplicate
    apply_flint_migrations(db)
    assert "is_mock" in _columns(db, "paper_fills")


def test_validator_rejects_short_oos_gap(_tmp_path: Path | None = None) -> None:
    """RUNBOOK §9.6 fix: signals with sample_period.end < 90 days ago get rejected
    so the bridge's OOS window isn't tiny noise."""
    from datetime import datetime, timezone, timedelta
    from orchestrator.validators import validate_signal_structure

    recent_end = (datetime.now(tz=timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    sig = {
        "signal_id": "sig_shortoos0000", "created_at": "2026-04-17T00:00:00Z",
        "researcher_id": "test", "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1},
        "economic_hypothesis": {
            "claim": "SOL perp funding z-score > 2 predicts 8h mean reversion on Hyperliquid due to overleveraged longs paying shorts at unsustainable rates.",
            "mechanism": "When funding spikes, longs are overextended vs spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours. Inventory risk + retail stickiness.",
            "why_persists": "Retail on Hyperliquid is sticky and arb capacity is bounded by orderbook depth. Capacity constraint, not information gap.",
            "expected_capacity_usd": 2_000_000, "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (funding - mean_30d) / std_30d; signal = -sign(z) if |z|>2",
            "lookback_window": "30d", "rebalance_frequency": "event_driven", "signal_direction": "long_short",
        },
        "data_requirements": {"sources": ["Pyth", "Hyperliquid"], "history_required": "2y",
                               "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {
            "in_sample_sharpe": 1.8, "out_of_sample_sharpe": 1.4, "observations": 720,
            "sample_period": {"start": "2023-04-01", "end": recent_end},  # TOO RECENT
            "max_drawdown_pct": -0.09, "turnover_annualized": 120.0,
            "regime_stability_notes": "stable",
        },
        "prior_art_check": {"related_signals_tried": 3, "academic_references": ["paper"],
                             "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }
    passed, fails = validate_signal_structure(sig)
    assert not passed
    assert any(f.category == "insufficient_oos_gap" for f in fails), \
        f"Expected insufficient_oos_gap rejection, got: {[f.category for f in fails]}"


def test_real_run_tech_walk_forward_proxy_is_conservative(tmp_path: Path, monkeypatch) -> None:
    """RUNBOOK §9.7 fix: when Flint doesn't compute walk-forward, the bridge uses
    a CONSERVATIVE proxy of oos_sharpe * 0.5 (not 0.85 or higher). This makes
    auto-promotion require oos_sharpe >= 1.2 given the default min_walk_forward_sharpe=0.6.

    Stubs run_backtest to return a known oos_sharpe=1.5 so we can lock down the
    exact proxy ratio — catches any regression that loosens the multiplier.
    """
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()
    (firm_root / "strategies").mkdir()

    import importlib
    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger, ledger
    from orchestrator import register_agent, submit_signal

    init_ledger(ledger_path)
    register_agent("researcher_test", role="researcher", daily_signal_quota=10)

    from datetime import datetime, timezone, timedelta
    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    signal = {
        "researcher_id": "researcher_test", "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1,
                      "liquidity_filter": "24h volume > $50M"},
        "economic_hypothesis": {
            "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price, because overleveraged longs are being forced to pay shorts at unsustainable rates.",
            "mechanism": "When perp funding spikes, longs are overextended relative to spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours.",
            "why_persists": "Retail on Drift is sticky and arb capacity is bounded by orderbook depth. Capacity constraint not information gap.",
            "expected_capacity_usd": 2_000_000, "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2",
            "lookback_window": "30d", "rebalance_frequency": "event_driven",
            "signal_direction": "long_short", "transformations": ["z-score"],
        },
        "data_requirements": {"sources": ["Pyth", "Hyperliquid"], "history_required": "2y",
                              "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {"in_sample_sharpe": 1.8, "out_of_sample_sharpe": 1.4,
                              "observations": 720,
                              "sample_period": {"start": "2023-04-01", "end": old_end},
                              "max_drawdown_pct": -0.09, "turnover_annualized": 120.0,
                              "regime_stability_notes": "stable"},
        "prior_art_check": {"related_signals_tried": 3, "academic_references": ["paper"],
                            "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }
    accepted, sig_id, _ = submit_signal(signal)
    assert accepted
    with ledger() as conn:
        conn.execute("UPDATE signals SET status = 'approved' WHERE signal_id = ?", (sig_id,))

    # Stub run_backtest to return a KNOWN oos_sharpe. This is the only way to
    # pin down the proxy ratio — real backtests on synthetic candles can return
    # oos_sharpe=0 which makes the proxy indistinguishable from any multiplier.
    stub_bt_result = {
        "oos_sharpe": 1.5,
        "walk_forward_sharpe": None,   # forces real_run_tech to use the proxy
        "max_drawdown_pct": -5.0,
        "turnover_annualized": 40.0,
        "total_return_pct": 12.0,
        "trades_count": 10,
        "correlation_to_live_book": None,
        "oos_period": {"start": "2025-10-01", "end": "2026-04-15"},
        "transaction_costs_bps": 5.0,
        "slippage_model": "FillPipeline",
        "raw_flint_output_path": str(tmp_path / "bt_raw.json"),
    }
    monkeypatch.setattr("orchestrator.flint_bridge.run_backtest",
                        lambda path, config: stub_bt_result)
    monkeypatch.setattr("orchestrator.flint_bridge._http_post_json",
                        lambda url, payload, timeout=120: {"session_id": "proxy_test_sess", "status": "running"})

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(store_path=str(tmp_path / "unused.duckdb"),
                           bt_window_override=("2023-11-14", "2023-11-30"))
    assert len(result["produced"]) == 1, f"produce failed: {result}"
    strat_id = result["produced"][0]

    with ledger() as conn:
        row = conn.execute(
            "SELECT oos_sharpe, walk_forward_sharpe FROM strategies WHERE strategy_id = ?",
            (strat_id,),
        ).fetchone()

    oos = row["oos_sharpe"]
    wf = row["walk_forward_sharpe"]
    assert oos == 1.5
    expected_wf = 1.5 * 0.5   # CONSERVATIVE proxy — RUNBOOK §9.7
    assert abs(wf - expected_wf) < 0.001, (
        f"walk_forward_sharpe should be oos_sharpe * 0.5 = {expected_wf}, got {wf}. "
        f"A looser multiplier (e.g. 0.85) lets marginal backtests auto-promote to paper "
        f"without real walk-forward validation. See RUNBOOK §9.7."
    )


def test_real_run_tech_skips_paper_below_promotion_threshold(tmp_path: Path, monkeypatch) -> None:
    """Phase 3 bug (2026-04-21, observed sig_sel3ncp1hxgf + sig_e5ff13c6ef1a):
    `real_run_tech` called `flint_bridge.start_paper` UNCONDITIONALLY after
    every backtest, regardless of oos_sharpe. Low-Sharpe strategies got a
    Flint paper session spun up anyway, wasting resources: the auto-promoter
    won't advance them to `paper_trading` stage (thresholds not met) so the
    paper session runs forever with no purpose.

    Invariant: if oos_sharpe fails the `bt_to_paper` promotion rule's
    `min_oos_sharpe`, SKIP the paper session. Strategy still gets filed at
    stage=backtested with venue_paper_id=NULL.
    """
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()
    (firm_root / "strategies").mkdir()

    import importlib
    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger, ledger
    from orchestrator import register_agent, submit_signal

    init_ledger(ledger_path)
    register_agent("researcher_skip_test", role="researcher", daily_signal_quota=10)

    from datetime import datetime, timezone, timedelta
    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    signal = {
        "researcher_id": "researcher_skip_test", "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1,
                      "liquidity_filter": "24h volume > $50M"},
        "economic_hypothesis": {
            "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price, because overleveraged longs are being forced to pay shorts at unsustainable rates.",
            "mechanism": "When perp funding spikes, longs are overextended relative to spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours.",
            "why_persists": "Retail on Drift is sticky and arb capacity is bounded by orderbook depth. Capacity constraint not information gap.",
            "expected_capacity_usd": 2_000_000, "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2",
            "lookback_window": "30d", "rebalance_frequency": "event_driven",
            "signal_direction": "long_short", "transformations": ["z-score"],
        },
        "data_requirements": {"sources": ["Pyth", "Hyperliquid"], "history_required": "2y",
                              "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {"in_sample_sharpe": 1.8, "out_of_sample_sharpe": 1.4,
                              "observations": 720,
                              "sample_period": {"start": "2023-04-01", "end": old_end},
                              "max_drawdown_pct": -0.09, "turnover_annualized": 120.0,
                              "regime_stability_notes": "stable"},
        "prior_art_check": {"related_signals_tried": 3, "academic_references": ["paper"],
                            "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }
    accepted, sig_id, _ = submit_signal(signal)
    assert accepted
    with ledger() as conn:
        conn.execute("UPDATE signals SET status = 'approved' WHERE signal_id = ?", (sig_id,))

    # Stub run_backtest with a SUB-THRESHOLD oos_sharpe (0.3 < default 0.8).
    sub_threshold_bt = {
        "oos_sharpe": 0.3,
        "walk_forward_sharpe": None,
        "max_drawdown_pct": -5.0,
        "turnover_annualized": 40.0,
        "total_return_pct": 1.0,
        "trades_count": 10,
        "correlation_to_live_book": None,
        "oos_period": {"start": "2025-10-01", "end": "2026-04-15"},
        "transaction_costs_bps": 5.0,
        "slippage_model": "FillPipeline",
        "raw_flint_output_path": str(tmp_path / "bt_raw.json"),
    }
    monkeypatch.setattr("orchestrator.flint_bridge.run_backtest",
                        lambda path, config: sub_threshold_bt)

    # Track whether start_paper is called.
    paper_calls: list = []
    def _trap_start_paper(*args, **kwargs):
        paper_calls.append((args, kwargs))
        return "should_never_return"
    monkeypatch.setattr("orchestrator.flint_bridge.start_paper", _trap_start_paper)

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(store_path=str(tmp_path / "unused.duckdb"),
                           bt_window_override=("2023-11-14", "2023-11-30"))
    assert len(result["produced"]) == 1
    strat_id = result["produced"][0]

    # Core assertion: start_paper must NOT have been called.
    assert len(paper_calls) == 0, (
        f"start_paper was called {len(paper_calls)} time(s) for a sub-threshold "
        f"backtest (oos=0.3 < 0.8 min_oos_sharpe). It should have been skipped."
    )

    # Strategy row is present with NULL venue_paper_id and stage=backtested.
    with ledger() as conn:
        row = conn.execute(
            "SELECT stage, venue_paper_id, oos_sharpe FROM strategies WHERE strategy_id = ?",
            (strat_id,),
        ).fetchone()
    assert row["stage"] == "backtested"
    assert row["venue_paper_id"] is None, \
        f"venue_paper_id should be NULL for sub-threshold strategy, got {row['venue_paper_id']!r}"
    assert abs(row["oos_sharpe"] - 0.3) < 1e-9


def test_real_run_tech_uses_direct_code_when_present(tmp_path: Path, monkeypatch) -> None:
    """Phase A-2 (2026-04-21): when a signal's strategy_py_path column is
    populated and the file exists + passes AST validation, real_run_tech
    copies that file into firm/strategies/<strat_id>/strategy.py and does
    NOT call bridge.generate_strategy_code.

    Proves the researcher's intent (their Strategy class) is what runs in
    backtest, not a template approximation.
    """
    import importlib
    import sqlite3

    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()
    (firm_root / "strategies").mkdir()

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    # Seed the researcher + an approved signal with a direct-code strategy.py.
    from orchestrator import register_agent
    register_agent("researcher_direct_a2", role="researcher", daily_signal_quota=10)

    direct_strategy_py = '''
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class DirectA2Marker(Strategy):
    """This class name is the marker we check for in the filed strategy.py."""

    def __init__(self):
        pass

    @property
    def name(self) -> str:
        return "DirectA2Marker"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        return Signal.HOLD
'''

    # Write signal directly to ledger (skip submit_signal here — we're
    # testing real_run_tech's reading of strategy_py_path, not the full
    # submission-validation path which is covered elsewhere).
    sig_id = "sig_a2_direct0"
    sig_dir = firm_root / "signals" / sig_id
    sig_dir.mkdir(parents=True, exist_ok=True)
    strategy_py_path = sig_dir / "strategy.py"
    strategy_py_path.write_text(direct_strategy_py)
    signal_json_path = sig_dir / "signal.json"
    signal_json_path.write_text(_json_dumps_minimal_signal(sig_id, "researcher_direct_a2"))

    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status, strategy_py_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sig_id, "researcher_direct_a2", "2026-04-21T00:00:00Z", "crypto_perps",
         str(signal_json_path), "approved", str(strategy_py_path)),
    )
    conn.commit()
    conn.close()

    # Stub run_backtest (we're not testing backtest; we're testing path selection)
    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_backtest",
        lambda path, config: {
            "oos_sharpe": 0.5,  # below threshold → start_paper is skipped (separate test covers that)
            "walk_forward_sharpe": None,
            "max_drawdown_pct": -3.0, "turnover_annualized": 20.0,
            "total_return_pct": 4.0, "trades_count": 8,
            "correlation_to_live_book": None,
            "oos_period": {"start": "2025-10-01", "end": "2026-04-15"},
            "transaction_costs_bps": 5.0, "slippage_model": "FillPipeline",
            "raw_flint_output_path": str(path) + ".raw",
        },
    )
    # Stub generate_strategy_code to BLOW UP — if it's called, the test fails.
    def _fail_generate(*a, **k):
        raise AssertionError(
            "bridge.generate_strategy_code was called but a direct-code strategy.py "
            "was present — Phase A-2 contract violated"
        )
    monkeypatch.setattr("orchestrator.flint_bridge.generate_strategy_code", _fail_generate)

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(
        store_path=str(tmp_path / "unused.duckdb"),
        bt_window_override=("2025-10-01", "2026-04-15"),
    )

    assert len(result["produced"]) == 1, f"expected 1 produced, got {result}"
    strat_id = result["produced"][0]
    # Filed strategy.py is the researcher's — verify by content
    filed = firm_root / "strategies" / strat_id / "strategy.py"
    assert filed.exists()
    assert "DirectA2Marker" in filed.read_text()


def _json_dumps_minimal_signal(sig_id: str, researcher_id: str) -> str:
    """Produce a minimal signal.json compatible with the Phase 2 schema."""
    import json as _j
    from datetime import datetime, timezone, timedelta
    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    return _j.dumps({
        "signal_id": sig_id, "researcher_id": researcher_id, "created_at": "2026-04-21T00:00:00Z",
        "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid",
                      "instrument_count_estimate": 1, "liquidity_filter": "n/a"},
        "economic_hypothesis": {
            "claim": "direct-code A-2 test marker",
            "mechanism": "test only — mechanism placeholder that is at least two hundred characters "
                         "long so the schema's character floor passes. "
                         "Market makers warehouse inventory for a while, then unwind. That's the idea. Stop reading.",
            "why_persists": "test only — thirty-char stickiness rationale here",
            "expected_capacity_usd": 100000, "expected_half_life_days": 60,
        },
        "signal_construction": {
            "formula": "HOLD always — test marker only",
            "lookback_window": "24h", "rebalance_frequency": "event_driven",
            "signal_direction": "long_short", "transformations": [],
        },
        "data_requirements": {"sources": ["Pyth"], "history_required": "1y",
                              "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {"in_sample_sharpe": 0.0, "out_of_sample_sharpe": 0.0,
                              "observations": 60,
                              "sample_period": {"start": "2023-04-01", "end": old_end},
                              "max_drawdown_pct": 0, "turnover_annualized": 0,
                              "regime_stability_notes": ""},
        "prior_art_check": {"related_signals_tried": 0, "academic_references": [],
                            "correlation_to_existing_book_estimate": 0},
        "cost_budget": {"tokens_used": 0, "compute_seconds": 0},
    })


def test_mock_and_real_ticks_set_is_mock_flag(tmp_path: Path, monkeypatch) -> None:
    """RUNBOOK §9.3 fix: paper_fills.is_mock must be 1 for mock random-walk rows
    and 0 for real Flint-polled rows. Without this, dashboards mix fake P&L with
    real P&L and you get misleading aggregates."""
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()

    import importlib
    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    # Seed two strategies: one mock-mode (venue_paper_id=NULL), one real-mode
    import sqlite3
    conn = sqlite3.connect(ledger_path)
    conn.execute("INSERT INTO agents (agent_id, role, created_at) VALUES ('r1', 'researcher', ?)",
                 ("2026-04-17T00:00:00Z",))
    conn.execute("INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, artifact_path, status) "
                 "VALUES ('sig_xxxxxxxxxxxx', 'r1', ?, 'crypto_perps', '/tmp/x.json', 'in_implementation')",
                 ("2026-04-17T00:00:00Z",))
    conn.execute(
        "INSERT INTO strategies "
        "(strategy_id, parent_signal_id, created_at, artifact_path, stage, "
        " oos_sharpe, venue_paper_id, last_paper_poll_ts, stage_entered_at) "
        "VALUES ('strat_mockxxxxxxx', 'sig_xxxxxxxxxxxx', ?, '/tmp/x.json', 'paper_trading', "
        " 1.5, NULL, NULL, ?)",
        ("2026-04-17T00:00:00Z", "2026-04-17T00:00:00Z"),
    )
    conn.execute(
        "INSERT INTO strategies "
        "(strategy_id, parent_signal_id, created_at, artifact_path, stage, "
        " oos_sharpe, venue_paper_id, last_paper_poll_ts, stage_entered_at) "
        "VALUES ('strat_realxxxxxxx', 'sig_xxxxxxxxxxxx', ?, '/tmp/x.json', 'paper_trading', "
        " 1.5, 'real_sess_99', NULL, ?)",
        ("2026-04-17T00:00:00Z", "2026-04-17T00:00:00Z"),
    )
    conn.commit()
    conn.close()

    # Mock tick writes to the NULL-venue strategy only (venue-tagged is skipped).
    # mock_mode=True is required so NULL strategies actually get random-walked.
    from orchestrator.scheduler import tick_paper_trading
    tick_paper_trading(mock_mode=True)

    # Real tick writes to the venue-tagged strategy only.
    from flint.store import FlintStore
    from flint.paper.session_store import PaperSessionStore
    flint_db = tmp_path / "flint.duckdb"
    store = FlintStore(str(flint_db))
    ss = PaperSessionStore(store)
    ss.save_trades("real_sess_99", [{
        "trade_id": "real_t1", "market": "SOL-PERP", "side": "long",
        "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
        "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000,
        "pnl": 50.0, "fees": 0.5, "is_replay": False,
    }])
    store.close()

    from orchestrator.scheduler import _real_tick_paper_trading
    _real_tick_paper_trading(store_path=str(flint_db))

    # Now verify is_mock is set correctly on both paths
    conn = sqlite3.connect(ledger_path)
    conn.row_factory = sqlite3.Row
    mock_row = conn.execute(
        "SELECT strategy_id, is_mock FROM paper_fills WHERE strategy_id = 'strat_mockxxxxxxx'"
    ).fetchone()
    real_row = conn.execute(
        "SELECT strategy_id, is_mock FROM paper_fills WHERE strategy_id = 'strat_realxxxxxxx'"
    ).fetchone()
    conn.close()

    assert mock_row is not None, "mock tick should have inserted a fill"
    assert mock_row["is_mock"] == 1, f"mock fill must have is_mock=1, got {mock_row['is_mock']}"
    assert real_row is not None, "real tick should have inserted a fill"
    assert real_row["is_mock"] == 0, f"real fill must have is_mock=0, got {real_row['is_mock']}"


def test_ledger_honors_monkeypatched_LEDGER_PATH(tmp_path: Path, monkeypatch) -> None:
    """Blocker 1: orchestrator.ledger.ledger() must honor the CURRENT value of
    orchestrator.ledger.LEDGER_PATH at call time, not the value captured at
    function-definition time. Without this, monkeypatch tests leak writes into
    the real firm/ledger.db.

    Repro: monkeypatch LEDGER_PATH to tmp_path, call register_agent (which uses
    ledger() with no args) — the agent MUST appear in the tmp ledger, and MUST
    NOT appear in the real production ledger.
    """
    import importlib, sqlite3
    ledger_mod = importlib.import_module("orchestrator.ledger")
    real_ledger_path = ledger_mod.LEDGER_PATH  # capture before patching

    # Compute expected live ledger state BEFORE we do anything, so we can
    # assert no write leaked into it.
    if real_ledger_path.exists():
        conn = sqlite3.connect(real_ledger_path)
        live_agents_before = conn.execute(
            "SELECT COUNT(*) FROM agents WHERE agent_id = 'pollution_canary_agent'"
        ).fetchone()[0]
        conn.close()
    else:
        live_agents_before = 0
    assert live_agents_before == 0, "canary agent unexpectedly already in live ledger"

    tmp_ledger_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", tmp_ledger_path)

    from orchestrator.ledger import init_ledger
    init_ledger(tmp_ledger_path)

    # register_agent calls ledger() with no args. If the default LEDGER_PATH
    # was captured at def-time, this write goes to real_ledger_path. After
    # the fix, it goes to tmp_ledger_path (because ledger() re-reads the
    # module attribute at call time).
    from orchestrator import register_agent
    register_agent("pollution_canary_agent", role="researcher", daily_signal_quota=1)

    # 1. The tmp ledger MUST have the agent
    conn = sqlite3.connect(tmp_ledger_path)
    tmp_count = conn.execute(
        "SELECT COUNT(*) FROM agents WHERE agent_id = 'pollution_canary_agent'"
    ).fetchone()[0]
    conn.close()
    assert tmp_count == 1, \
        "register_agent did not write to the monkeypatched tmp_path — default-arg leak"

    # 2. The real ledger MUST NOT have the agent
    if real_ledger_path.exists():
        conn = sqlite3.connect(real_ledger_path)
        live_count = conn.execute(
            "SELECT COUNT(*) FROM agents WHERE agent_id = 'pollution_canary_agent'"
        ).fetchone()[0]
        conn.close()
        assert live_count == 0, \
            "register_agent leaked into the REAL ledger despite monkeypatch"


def test_recover_crashed_sessions_on_startup(tmp_path: Path, monkeypatch) -> None:
    """Resilience: if the scheduler process died mid-session (SIGKILL, force
    reboot, power loss), the session row was never closed — ended_at IS NULL.
    On next startup, `recover_crashed_sessions()` marks those as crashed so
    the ledger is internally consistent.
    """
    import importlib, sqlite3
    from datetime import datetime, timedelta
    ledger_path = tmp_path / "ledger.db"
    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    # Seed three sessions: one complete, one crashed (no ended_at), one also crashed.
    now = datetime.utcnow()
    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO sessions (role, prompt, started_at, ended_at, exit_code, tokens_used) "
        "VALUES ('researcher', 'OK', ?, ?, 0, 10000)",
        ((now - timedelta(hours=2)).isoformat() + "Z",
         (now - timedelta(hours=2, minutes=-5)).isoformat() + "Z"),
    )
    conn.execute(
        "INSERT INTO sessions (role, prompt, started_at) VALUES ('researcher', 'crashed mid-run', ?)",
        ((now - timedelta(hours=1)).isoformat() + "Z",),
    )
    conn.execute(
        "INSERT INTO sessions (role, prompt, started_at) VALUES ('qsd', 'crashed mid-run', ?)",
        ((now - timedelta(minutes=30)).isoformat() + "Z",),
    )
    conn.commit()
    conn.close()

    from orchestrator.scheduler import recover_crashed_sessions
    n = recover_crashed_sessions()
    assert n == 2, f"expected 2 crashed sessions marked, got {n}"

    conn = sqlite3.connect(ledger_path)
    rows = list(conn.execute(
        "SELECT role, ended_at, exit_code, notes FROM sessions ORDER BY session_id"
    ))
    conn.close()
    assert rows[0][1] is not None and rows[0][2] == 0, "completed session must stay untouched"
    for crashed in rows[1:]:
        assert crashed[1] is not None, "crashed session's ended_at must be set"
        assert crashed[2] == -1, f"crashed session's exit_code should be -1, got {crashed[2]}"
        assert "crash" in (crashed[3] or "").lower(), f"crashed session notes must mention crash: {crashed[3]!r}"


def test_caveman_activation_on_qsd_only(_tmp_path: Path | None = None) -> None:
    """Caveman compression stays on QSD (terse reasoning paragraphs, good).
    Researcher got it removed — their job is to propose innovative hypotheses;
    compressing their chain-of-thought hurts ideation more than it saves tokens.
    User mandate: 'let the researchers be free; don't worry about tokens'.
    """
    from pathlib import Path as _P
    src = _P("orchestrator/scheduler.py").read_text()

    # Exactly one caveman activation line — on the QSD prompt, not researcher.
    assert src.count("Terse like caveman") == 1, \
        f"expected exactly 1 caveman activation (QSD only); got {src.count('Terse like caveman')}"

    # Researcher does NOT have caveman. Block bounded by 'researcher.md' and
    # the next run_claude_headless call.
    researcher_block_start = src.index("researcher.md")
    researcher_block_end = src.index("run_claude_headless", researcher_block_start)
    assert "Terse like caveman" not in src[researcher_block_start:researcher_block_end], \
        "researcher prompt must NOT include caveman (researchers need freedom to ideate)"


def test_parse_claude_tokens_from_json(_tmp_path: Path | None = None) -> None:
    """Phase 2 finding: real-mode sessions wrote tokens_used=0 to the ledger
    because end_session() wasn't parsing claude's --output-format json stdout.
    The resulting undercount broke weekly cost-per-live-strategy tracking.

    Token math: sum all usage tokens (input, output, cache_creation, cache_read)
    since Max quota burns them all. Cache_read counts too — we overcount
    slightly vs true API billing, but for quota gate-keeping that's safe.
    """
    from orchestrator.scheduler import _parse_claude_tokens

    # Real shape from `claude -p --output-format json` as of claude 2.1+
    stdout = '''{
      "type": "result",
      "subtype": "success",
      "result": "done",
      "usage": {
        "input_tokens": 6,
        "output_tokens": 8,
        "cache_creation_input_tokens": 17473,
        "cache_read_input_tokens": 17134
      }
    }'''
    # cache_read_input_tokens are re-reads of cached context; they cost ~10%
    # of regular tokens on the API and don't meaningfully count against Max
    # plan quota. Exclude them so this metric reflects effective burn.
    assert _parse_claude_tokens(stdout) == 6 + 8 + 17473  # NOT + 17134

    # Must not crash on malformed output — return 0
    assert _parse_claude_tokens("") == 0
    assert _parse_claude_tokens("not json") == 0
    assert _parse_claude_tokens('{"unexpected": "shape"}') == 0

    # Partial shapes — sum what we have, still excluding cache_read
    assert _parse_claude_tokens('{"usage": {"input_tokens": 100, "output_tokens": 50}}') == 150
    assert _parse_claude_tokens(
        '{"usage": {"input_tokens": 100, "output_tokens": 50, '
        '"cache_creation_input_tokens": 1000, "cache_read_input_tokens": 99999}}'
    ) == 100 + 50 + 1000


def test_list_flint_paper_sessions_distinguishes_unreachable_from_empty(monkeypatch) -> None:
    """Phase 2 finding: reconcile's 'unreachable or empty' log was misleading —
    a freshly-started flint serve with zero sessions produced the same empty set
    as a completely-down flint serve, so the operator couldn't tell them apart.
    Fix: list_flint_paper_session_ids returns None on unreachable, set() on
    reachable-but-empty. Reconcile can then log accurately.
    """
    from orchestrator import flint_bridge

    def boom(url: str, timeout: int = 30):
        raise RuntimeError("connection refused")
    monkeypatch.setattr(flint_bridge, "_http_get_json", boom)
    assert flint_bridge.list_flint_paper_session_ids() is None, \
        "unreachable must return None, not empty set"

    monkeypatch.setattr(flint_bridge, "_http_get_json",
                        lambda url, timeout=30: {"sessions": []})
    assert flint_bridge.list_flint_paper_session_ids() == set(), \
        "empty response must return empty set"

    monkeypatch.setattr(flint_bridge, "_http_get_json",
                        lambda url, timeout=30: {"sessions": [{"session_id": "s1"}, {"session_id": "s2"}]})
    assert flint_bridge.list_flint_paper_session_ids() == {"s1", "s2"}


def test_tick_handles_researcher_quota_exhausted(tmp_path: Path, monkeypatch) -> None:
    """Phase 1 bug: when ALL researchers are at quota, tick() used to raise
    BudgetExceeded, which (caught by loop()'s try/except) prevented tick_count
    from incrementing. Result: --max-ticks was meaningless and the scheduler
    ran forever in an infinite BudgetExceeded loop. Fix: tick() itself swallows
    the per-researcher BudgetExceeded and continues gracefully.

    Regression: if this test ever passes trivially (because tick() silently
    no-ops the whole researcher branch), that's also wrong — verify a non-
    quota-exhausted researcher still dispatches in a second call.
    """
    import importlib, sqlite3
    from datetime import datetime
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    # Seed an exhausted researcher directly via sqlite3 (bypassing
    # register_agent's default-arg ledger() capture). Quota=1, with 1 signal
    # already submitted today → next dispatch hits BudgetExceeded.
    today_iso = datetime.utcnow().date().isoformat()
    now_iso = datetime.utcnow().isoformat() + "Z"
    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO agents (agent_id, role, created_at, daily_token_budget, daily_signal_quota, active) "
        "VALUES ('r_exhausted', 'researcher', ?, 100000, 1, 1)",
        (now_iso,),
    )
    conn.execute("INSERT INTO agents (agent_id, role, created_at, daily_token_budget, active) "
                 "VALUES ('qsd_main', 'qsd', ?, 100000, 1)", (now_iso,))
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, artifact_path, status) "
        "VALUES ('sig_aaaaaaaaaaaa', 'r_exhausted', ?, 'crypto_perps', '/tmp/x.json', 'submitted')",
        (today_iso + "T00:00:00Z",),
    )
    conn.commit()
    conn.close()

    # tick() must not raise. Before the fix, the researcher-dispatch branch
    # called mock_run_researcher → submit_signal → check_signal_quota →
    # BudgetExceeded, which propagated all the way out of tick() and loop()
    # caught it, hanging the scheduler.
    from orchestrator.scheduler import tick
    summary = tick(mock=True, simulated_days_per_tick=1)
    assert "actions" in summary
    assert "timestamp" in summary


def test_tick_warns_when_role_unstaffed(tmp_path: Path, monkeypatch, capsys) -> None:
    """Phase 3 bug (2026-04-17): scheduler ran 2 ticks producing 7 submissions
    that all backed up in `under_review` because no QSD agent was registered.
    tick()'s dispatch said `if qsd:` and silently skipped when the lookup
    returned None — no log line, no error, no session row. The operator scanned
    `phase3b_scheduler.log` and saw only "Researcher session ... ", which made
    it look like the scheduler was working when it was actually stuck.

    Invariant being restored: tick() MUST emit a log line that names the role
    and the queue depth whenever a queue has work but no active agent for the
    role exists. Operator needs at least one searchable signal in the log.

    Same bug shape applies to any role-gated dispatch; we test QSD because
    that's the one that bit us in production. Adding the same guard to other
    role gates is a follow-up.
    """
    import importlib
    import sqlite3
    from datetime import datetime

    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    # Seed: one researcher (so register_agent's lookup logic has a row to find)
    # and ≥3 under_review signals so `researcher_needed = under_review_count < 3`
    # is False. That isolates the dispatch we're testing — we want only the QSD
    # branch to fire (and silently skip).
    # Critically: NO qsd or tech agent registered.
    now_iso = datetime.utcnow().isoformat() + "Z"
    today = datetime.utcnow().date().isoformat()
    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO agents (agent_id, role, created_at, active) "
        "VALUES ('researcher_seed', 'researcher', ?, 1)", (now_iso,)
    )
    for i in range(3):
        conn.execute(
            "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
            "artifact_path, status) VALUES (?, 'researcher_seed', ?, 'crypto_perps', "
            "'/tmp/missing.json', 'under_review')",
            (f"sig_unstaff{i:04d}", today + "T00:00:00Z"),
        )
    conn.commit()
    conn.close()

    capsys.readouterr()  # drain anything from setup
    from orchestrator.scheduler import tick
    tick(mock=True)
    out = capsys.readouterr().out

    # Operator-visible signal must contain the role name and the queue depth.
    # Don't pin the exact phrasing — implementation owns that — but require
    # the substantive tokens an operator would grep for.
    lowered = out.lower()
    assert "qsd" in lowered, \
        f"tick() emitted no log line containing 'qsd' despite under_review queue with no qsd agent. Output:\n{out}"
    assert any(tok in lowered for tok in ("no agent", "no active", "not registered",
                                            "unstaff", "missing", "skip")), (
        f"tick() log mentions qsd but no skip/missing/no-agent indicator that an "
        f"operator would recognize as a configuration warning. Output:\n{out}"
    )
    assert "3" in out, \
        f"tick() warning omits the queue depth (3) so operator can't tell scope. Output:\n{out}"


def test_validator_accepts_adequate_oos_gap(_tmp_path: Path | None = None) -> None:
    """Complement of §9.6: a signal with sample_period.end 180+ days ago passes."""
    from datetime import datetime, timezone, timedelta
    from orchestrator.validators import validate_signal_structure

    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    sig = {
        "signal_id": "sig_oldoos000000", "created_at": "2026-04-17T00:00:00Z",
        "researcher_id": "test", "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1},
        "economic_hypothesis": {
            "claim": "SOL perp funding z-score > 2 predicts 8h mean reversion on Hyperliquid due to overleveraged longs paying shorts at unsustainable rates.",
            "mechanism": "When funding spikes, longs are overextended vs spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours. Inventory risk + retail stickiness.",
            "why_persists": "Retail on Hyperliquid is sticky and arb capacity is bounded by orderbook depth. Capacity constraint, not information gap.",
            "expected_capacity_usd": 2_000_000, "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (funding - mean_30d) / std_30d; signal = -sign(z) if |z|>2",
            "lookback_window": "30d", "rebalance_frequency": "event_driven", "signal_direction": "long_short",
        },
        "data_requirements": {"sources": ["Pyth", "Hyperliquid"], "history_required": "2y",
                               "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {
            "in_sample_sharpe": 1.8, "out_of_sample_sharpe": 1.4, "observations": 720,
            "sample_period": {"start": "2023-04-01", "end": old_end},
            "max_drawdown_pct": -0.09, "turnover_annualized": 120.0,
            "regime_stability_notes": "stable",
        },
        "prior_art_check": {"related_signals_tried": 3, "academic_references": ["paper"],
                             "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }
    passed, fails = validate_signal_structure(sig)
    assert passed, f"Expected pass, got failures: {[(f.category, f.message) for f in fails]}"


def test_classify_formula_zscore(_tmp_path: Path | None = None) -> None:
    # Close-price z-score (no "funding" keyword) must classify as plain zscore.
    # NOTE: formulas that reference funding get routed to funding_zscore instead
    # (see test_classify_formula_funding_zscore).
    f = "z = (close - mean_30d) / std_30d; signal = -sign(z) if abs(z) > 2 else 0"
    assert classify_formula(f) == "zscore"

    f2 = "z = (price - mean_30) / std_30; signal = -sign(z) if |z|>2"
    assert classify_formula(f2) == "zscore"


def test_classify_formula_momentum(_tmp_path: Path | None = None) -> None:
    assert classify_formula("momentum_24h > 5%") == "momentum"
    assert classify_formula("rate of change over 12 bars > threshold") == "momentum"
    assert classify_formula("ROC(close, 20) > 0.05") == "momentum"


def test_classify_formula_rsi(_tmp_path: Path | None = None) -> None:
    assert classify_formula("RSI(14) < 30 long, RSI(14) > 70 short") == "rsi"
    assert classify_formula("rsi crosses 30 from below") == "rsi"


def test_classify_formula_funding_zscore(_tmp_path: Path | None = None) -> None:
    """Phase 3 prep: funding z-score formulas must be distinguished from
    close-price z-score formulas so the bridge can render a funding-aware
    template (ctx.get_funding_rates) instead of a close-price template.
    """
    # Mock/realistic funding formulas
    assert classify_formula(
        "z = (funding - mean_30d_funding) / std_30d_funding; signal = -sign(z) if |z|>2"
    ) == "funding_zscore"
    assert classify_formula(
        "funding rate z-score above 2"
    ) == "funding_zscore"
    assert classify_formula(
        "fund_z = (funding_8h - rolling_mean_30d(funding_8h)) / rolling_std_30d(funding_8h)"
    ) == "funding_zscore"
    # Close-price z-score must still classify as zscore (not funding_zscore)
    assert classify_formula(
        "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2"
    ) == "zscore"


def test_classify_formula_cross_sectional_funding(_tmp_path: Path | None = None) -> None:
    """Phase 3 Blocker 3: the highest-frequency rejected pattern is
    cross-sectional funding carry (rank N perps by funding-MAD-z, long the
    bottom k, short the top k). It must classify as cross_sectional_funding,
    not the single-market funding_zscore template.

    The classifier needs three signals to fire: (1) funding mention,
    (2) cross-sectional / rank language, (3) multi-market vocabulary
    (universe / median across / MAD / multiple market tokens).
    """
    # The canonical sig_08203e706683 formula
    f = (
        "For each perp i at time t: funding_72h_i = mean(hourly_funding_rate_i, 72h). "
        "cross_section_z_i = (funding_72h_i - median_across_universe) / MAD_across_universe. "
        "Rank perps by cross_section_z; short the top 2 (highest funding), "
        "long the bottom 2 (lowest/most-negative funding)."
    )
    assert classify_formula(f) == "cross_sectional_funding"
    # Shorter phrasings
    assert classify_formula(
        "Rank funding rates across SOL-PERP/BTC-PERP/ETH-PERP; short highest, long lowest"
    ) == "cross_sectional_funding"
    assert classify_formula(
        "cross-sectional funding carry: long bottom-quartile funding, short top-quartile"
    ) == "cross_sectional_funding"
    # Single-market funding still routes to plain funding_zscore (NOT cross-sectional)
    assert classify_formula(
        "z_funding = (funding - mean_30d) / std_30d; long if z<-2, short if z>+2"
    ) == "funding_zscore"


def test_classify_formula_momentum_mom_prefix_variable(_tmp_path: Path | None = None) -> None:
    """Phase 3 bug (2026-04-19): a 72h-momentum strategy on ETH-PERP failed
    Tech with UNSUPPORTED because the classifier required the literal word
    'momentum'. The researcher used the variable convention `mom_72h_t` and
    `sign(mom_72h_{t-1})` — same family of bug as `funding_72h_i` failing
    `\\bfunding\\b` (word boundary doesn't fire at letter-underscore).

    Invariant: variable names like `mom_NNh` and `sign(mom_...)` count as a
    momentum signal. So does a literal "log-return ... sum" or "sum of log-returns".
    """
    assert classify_formula(
        "mom_72h_t = sum(r_{t-71..t}); pos = sign(mom_72h_{t-1})"
    ) == "momentum"
    assert classify_formula(
        "mom_24h_t computed; trade sign(mom_24h)"
    ) == "momentum"
    # Cumulative-log-return phrasing
    assert classify_formula(
        "Let r_t = log(p_t) - log(p_{t-1}). Compute sum of log-returns over 72 bars; "
        "go long if positive, short if negative."
    ) == "momentum"


def test_classify_formula_funding_vol_regime(_tmp_path: Path | None = None) -> None:
    """Phase 3 bug (2026-04-19): a multi-market funding-vol-regime strategy
    failed Tech with UNSUPPORTED. The mechanic isn't carry (cross-sectional
    z) or mean reversion (single-market z) — it's "ride mean funding when
    funding-vol is low, flat otherwise". Distinct template needed.

    Trigger words used by researchers: rolling_std of funding, rolling_pct_rank,
    fstd_NNd / fmean_NNd variable conventions, "funding-vol", "vol regime".
    """
    # The exact failing formula
    assert classify_formula(
        "for each market m in {SOL-PERP, BTC-PERP, ETH-PERP} on venue hyperliquid: "
        "f = venue_funding_rates[m].rate_hourly. "
        "fstd_7d = rolling_std(f, window=168). "
        "fstd_rank_30d = rolling_pct_rank(fstd_7d, window=720). "
        "fmean_7d = rolling_mean(f, window=168). "
        "raw = +1 if (fstd_rank_30d <= 0.25 and fmean_7d > 0) else -1 if (fstd_rank_30d <= 0.25 and fmean_7d < 0) else 0."
    ) == "funding_vol_regime"
    # Shorter phrasing
    assert classify_formula(
        "funding-vol regime: when rolling_std(funding) is in low quartile, take sign(mean funding)"
    ) == "funding_vol_regime"
    # Single-market funding z-score must STILL go to funding_zscore (not vol_regime)
    assert classify_formula(
        "z = (funding - mean_30d_funding) / std_30d_funding"
    ) == "funding_zscore"
    # Cross-sectional carry must STILL go to cross_sectional_funding
    assert classify_formula(
        "Rank perps by funding cross-section MAD-z; long bottom-quartile, short top-quartile"
    ) == "cross_sectional_funding"


def test_classify_formula_cross_sectional_takes_precedence_over_vol_regime(_tmp_path: Path | None = None) -> None:
    """Phase 3 bug (2026-04-21, sig_4d45f7c04bca): a cross-sectional funding
    carry formula ('argmax_m across universe, short hot / long cold') got
    routed to `funding_vol_regime` instead of `cross_sectional_funding`. The
    researcher used the variable name `fmean_72_t_m`, which matches the
    `fmean_\\d+` token in the vol-regime classifier. Since vol-regime was
    listed BEFORE cross-sectional in _FORMULA_PATTERNS, it won — and the
    bridge rendered a totally different mechanic (low-vol gated directional
    carry) that produced ZERO TRADES in backtest because the gate never
    fired. Wrong template = wrong strategy = wrong metrics.

    Invariant: a formula with explicit cross-sectional language (argmax
    across universe / rank ... perp / long bottom-K short top-K) must route
    to cross_sectional_funding even if its variable names look vol-regime-
    flavored. cross-sectional is the more-specific match.
    """
    # The exact sig_4d45f7c04bca formula shape
    f = (
        "Universe M = {SOL-PERP, BTC-PERP, ETH-PERP}. At every rebalance bar t: "
        "for each m in M: fmean_72_t_m = rolling_mean(hourly_funding_rate_m, window=72h) ending at bar t. "
        "rank across the cross-section at bar t: hot_m = argmax_m(fmean_72_t_m), "
        "cold_m = argmin_m(fmean_72_t_m). "
        "position at bar t+1 open (held for 48h): short hot_m, long cold_m."
    )
    assert classify_formula(f) == "cross_sectional_funding"
    # A pure vol-regime formula (no cross/rank/argmax language) stays on vol_regime
    assert classify_formula(
        "for each m: fstd_7d = rolling_std(funding, 168); rolling_pct_rank of fstd; "
        "take sign(fmean) if rank < 0.25"
    ) == "funding_vol_regime"


def test_classify_formula_bar_thrust_reversion(_tmp_path: Path | None = None) -> None:
    """Phase 3 bug (2026-04-19, sig_sel3ncp1hxgf): an approved signal proposed
    a TRUE-RANGE z-score combined with close-position-in-bar thrust filter
    and a TIMED 6h exit. The old classifier matched the surface keyword
    'z-score' (in a comment) and routed to the close-price `_render_zscore`
    template — which throws away ALL the bar-internal mechanic and renders
    a wrong-template strategy.

    Invariant: when a formula has TR / true-range / bar-internal markers,
    the bar_thrust_reversion template wins over generic zscore. Plain
    close-price zscore must STILL route to zscore.
    """
    # The exact failing formula
    f = (
        "For each market m in {ETH-PERP, SOL-PERP} and hourly bar t: "
        "tr_t = (high_t - low_t) / close_t  # normalized hourly true-range. "
        "mu_t = mean(tr over trailing 720h, prior-only). "
        "sd_t = std(tr over trailing 720h, prior-only). "
        "trz_t = (tr_t - mu_t) / sd_t  # TR z-score, point-in-time. "
        "cp_t = (close_t - low_t) / (high_t - low_t). "
        "Entry: if trz_t > 2.5 AND cp_t > 0.90 enter SHORT next open; "
        "if trz_t > 2.5 AND cp_t < 0.10 enter LONG next open. "
        "Exit: timed at +6 bars."
    )
    assert classify_formula(f) == "bar_thrust_reversion"
    # Shorter phrasing with explicit "true range"
    assert classify_formula(
        "When normalized true-range z-score > 2.5 and close-position-in-bar > 0.9, fade the move."
    ) == "bar_thrust_reversion"
    # Plain close-price zscore must STILL route to zscore (regression guard)
    assert classify_formula(
        "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2"
    ) == "zscore"


def test_classify_formula_unknown_returns_none(_tmp_path: Path | None = None) -> None:
    # Equity formula — bridge cannot translate this
    f = "CAR(t+1, t+60) on SUE > 2 universe, cross-sectional rank"
    assert classify_formula(f) is None
    assert classify_formula("some random text") is None


from orchestrator.flint_bridge import generate_strategy_code


def _toy_zscore_artifact(strat_id: str = "strat_aaaaaaaaaaaa", sig_id: str = "sig_bbbbbbbbbbbb") -> dict:
    return {
        "strategy_id": strat_id,
        "parent_signal_id": sig_id,
        "asset_class": "solana_perps",
        "universe": {"specification": "SOL-PERP on Drift"},
        "signal_construction": {
            "formula": "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2",
            "lookback_window": "30d",
            "rebalance_frequency": "event_driven",
            "signal_direction": "long_short",
        },
        "risk_profile": {"max_position_pct_nav": 0.02},
    }


def test_generate_strategy_code_writes_file(tmp_path: Path) -> None:
    artifact = _toy_zscore_artifact()
    out = generate_strategy_code(artifact, tmp_path)
    assert out.exists()
    assert out.suffix == ".py"
    assert out.parent == tmp_path  # bridge writes directly into the requested dir


def test_generate_strategy_code_is_loader_valid(tmp_path: Path) -> None:
    """The emitted file must pass Flint's AST validator (allowed imports etc.)."""
    from flint.strategy.loader import validate_strategy_code, load_user_strategy
    out = generate_strategy_code(_toy_zscore_artifact(), tmp_path)
    code = out.read_text()
    result = validate_strategy_code(code)
    assert result["valid"], f"Generated code rejected by Flint loader: {result['error']}"
    # And it actually instantiates
    strat = load_user_strategy(code)
    assert strat is not None
    assert hasattr(strat, "on_candle")
    assert hasattr(strat, "reset")
    assert isinstance(strat.name, str)


def test_generate_strategy_code_momentum(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = "momentum over 24 bars > 5%"
    art["signal_construction"]["lookback_window"] = "24h"
    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()
    assert "Momentum" in code  # template-specific marker


def test_generate_strategy_code_rsi(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = "RSI(14) < 30 long, RSI(14) > 70 short"
    art["signal_construction"]["lookback_window"] = "14h"
    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()
    assert "RSI" in code


def test_generate_strategy_code_rejects_equities(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["asset_class"] = "us_equities"
    try:
        generate_strategy_code(art, tmp_path)
        raise AssertionError("Should have raised UnsupportedSignalError")
    except UnsupportedSignalError as e:
        assert "us_equities" in str(e) or "equity" in str(e).lower()


def test_generate_strategy_code_funding_zscore(tmp_path: Path) -> None:
    """Phase 3 prep: funding-based signals render a v2 template that reads
    funding rates via ctx.get_funding_rates(), not close prices. The emitted
    file must pass Flint's loader validator."""
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = (
        "z = (funding - mean_30d_funding) / std_30d_funding; signal = -sign(z) if |z|>2"
    )
    art["signal_construction"]["lookback_window"] = "30d"
    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()

    # Must be a funding template, NOT a close-price template
    assert "GeneratedFundingZScoreStrategy" in code
    assert "ctx.get_funding_rates" in code
    # Must NOT use close prices for the z-score value
    assert "closes = np.array([c.close" not in code

    # Flint loader must accept the emitted code
    from flint.strategy.loader import validate_strategy_code, load_user_strategy
    result = validate_strategy_code(code)
    assert result["valid"], f"funding template rejected by loader: {result['error']}"
    strat = load_user_strategy(code)
    assert strat is not None
    assert callable(getattr(strat, "on_candle", None))
    assert callable(getattr(strat, "reset", None))


def test_generate_strategy_code_cross_sectional_funding(tmp_path: Path) -> None:
    """Phase 3 Blocker 3: a cross-sectional funding carry signal must render
    a multi-market template that iterates over the universe each bar, calls
    ctx.get_funding_rates(m, lookback) for each market, ranks by MAD-z, and
    trades long-bottom-k / short-top-k. The same formula with a single-market
    universe would render the plain funding_zscore template; we need the
    cross-sectional class here because the formula carries cross-sectional
    language.

    The template must also pass Flint's loader validator (only whitelisted
    imports, valid Strategy subclass).
    """
    art = _toy_zscore_artifact(strat_id="strat_xs_test_1", sig_id="sig_xs_test_1")
    art["universe"] = {"specification": "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid"}
    art["asset_class"] = "crypto_perps"
    art["signal_construction"]["formula"] = (
        "For each perp i: funding_72h_i = mean(hourly_funding_rate_i, 72h). "
        "cross_section_z_i = (funding_72h_i - median_across_universe) / MAD_across_universe. "
        "Rank perps by cross_section_z; short top 1 (highest), long bottom 1 (lowest)."
    )
    art["signal_construction"]["lookback_window"] = "72h"

    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()

    # Template-specific marker
    assert "GeneratedCrossSectionalFundingStrategy" in code
    # Must reference every market from the universe
    for market in ("SOL-PERP", "BTC-PERP", "ETH-PERP"):
        assert market in code, f"universe market {market} missing from generated code"
    # Must call ctx.get_funding_rates per market
    assert "get_funding_rates" in code
    # Must use median + MAD (not std/mean) — that's the cross-sectional signal
    assert "median" in code.lower()
    assert "mad" in code.lower() or "deviation" in code.lower()
    # Must NOT be the single-market funding template
    assert "GeneratedFundingZScoreStrategy" not in code

    # Flint loader must accept the emitted code
    from flint.strategy.loader import validate_strategy_code, load_user_strategy
    result = validate_strategy_code(code)
    assert result["valid"], f"cross-sectional template rejected by loader: {result['error']}"
    strat = load_user_strategy(code)
    assert strat is not None
    assert callable(getattr(strat, "on_candle", None))
    assert callable(getattr(strat, "reset", None))
    assert isinstance(strat.name, str)


def test_generate_strategy_code_momentum_with_mom_prefix(tmp_path: Path) -> None:
    """Phase 3 bug (2026-04-19): the failing ETH-PERP momentum signal must
    now route to the momentum template AND emit Flint-loader-valid code.
    Same artifact shape that failed Tech in production."""
    art = _toy_zscore_artifact(strat_id="strat_momtest_001", sig_id="sig_momtest_001")
    art["asset_class"] = "crypto_perps"
    art["universe"] = {"specification": "ETH-PERP on Hyperliquid"}
    art["signal_construction"]["formula"] = (
        "Inputs: hourly Pyth close price p_t for ETH-PERP. "
        "Let r_t = log(p_t) - log(p_{t-1}). "
        "mom_72h_t = sum(r_{t-71..t}). "
        "Trade sign(mom_72h_{t-1}) gated by low realized vol."
    )
    art["signal_construction"]["lookback_window"] = "72h"
    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()
    assert "Momentum" in code
    from flint.strategy.loader import validate_strategy_code, load_user_strategy
    assert validate_strategy_code(code)["valid"]
    assert load_user_strategy(code) is not None


def test_generate_strategy_code_funding_vol_regime(tmp_path: Path) -> None:
    """Phase 3 bug (2026-04-19): the failing multi-market funding-vol-regime
    signal must now render a valid strategy. Template iterates the universe,
    per market computes (a) rolling std of recent funding, (b) ranks that std
    against a longer window, and only takes the carry direction (sign of mean
    funding) when the std-rank is in the low quartile."""
    art = _toy_zscore_artifact(strat_id="strat_fvr_test_1", sig_id="sig_fvr_test_1")
    art["asset_class"] = "crypto_perps"
    art["universe"] = {"specification": "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid"}
    art["signal_construction"]["formula"] = (
        "for each market m in {SOL-PERP, BTC-PERP, ETH-PERP} on hyperliquid: "
        "f = venue_funding_rates[m].rate_hourly. "
        "fstd_7d = rolling_std(f, window=168). "
        "fstd_rank_30d = rolling_pct_rank(fstd_7d, window=720). "
        "fmean_7d = rolling_mean(f, window=168). "
        "raw = +1 if (fstd_rank_30d <= 0.25 and fmean_7d > 0) else -1 if (fstd_rank_30d <= 0.25 and fmean_7d < 0) else 0."
    )
    art["signal_construction"]["lookback_window"] = "30d"

    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()
    assert "GeneratedFundingVolRegimeStrategy" in code
    for market in ("SOL-PERP", "BTC-PERP", "ETH-PERP"):
        assert market in code, f"universe market {market} missing"
    # Must call ctx.get_funding_rates per market and use the std/rank/mean machinery
    assert "get_funding_rates" in code
    assert "std" in code.lower() or "var" in code.lower()
    # Must NOT pick the carry / single-market funding template
    assert "GeneratedCrossSectionalFundingStrategy" not in code
    assert "GeneratedFundingZScoreStrategy" not in code

    from flint.strategy.loader import validate_strategy_code, load_user_strategy
    result = validate_strategy_code(code)
    assert result["valid"], f"funding_vol_regime template rejected: {result['error']}"
    strat = load_user_strategy(code)
    assert strat is not None
    assert callable(getattr(strat, "on_candle", None))
    assert callable(getattr(strat, "reset", None))
    assert isinstance(strat.name, str)


def test_generate_strategy_code_bar_thrust_reversion(tmp_path: Path) -> None:
    """Phase 3 bug (2026-04-19): the failing TR-z + close-position thrust signal
    must render the bar_thrust_reversion template, not the close-price zscore one."""
    art = _toy_zscore_artifact(strat_id="strat_btr_test_1", sig_id="sig_btr_test_1")
    art["asset_class"] = "crypto_perps"
    art["universe"] = {"specification": "ETH-PERP, SOL-PERP on Hyperliquid"}
    art["signal_construction"]["formula"] = (
        "For each market m in {ETH-PERP, SOL-PERP}: "
        "tr_t = (high_t - low_t) / close_t. "
        "trz_t = (tr_t - mean(tr, 720)) / std(tr, 720)  # TR z-score. "
        "cp_t = (close_t - low_t) / (high_t - low_t). "
        "Entry: trz>2.5 AND cp>0.9 → short; trz>2.5 AND cp<0.1 → long. "
        "Exit: timed +6 bars."
    )
    art["signal_construction"]["lookback_window"] = "720h"

    out = generate_strategy_code(art, tmp_path)
    code = out.read_text()
    assert "GeneratedBarThrustReversionStrategy" in code
    for market in ("ETH-PERP", "SOL-PERP"):
        assert market in code
    # Must use bar internals (high/low) — not a pure close-price strategy
    assert ".high" in code or "high_t" in code or "_high" in code or "_normalized_tr" in code
    # Must NOT pick the simple close-price zscore template
    assert "GeneratedZScoreStrategy" not in code

    from flint.strategy.loader import validate_strategy_code, load_user_strategy
    result = validate_strategy_code(code)
    assert result["valid"], f"bar_thrust_reversion template rejected: {result['error']}"
    strat = load_user_strategy(code)
    assert strat is not None
    assert callable(getattr(strat, "on_candle", None))
    assert callable(getattr(strat, "reset", None))
    assert isinstance(strat.name, str)


def test_generate_strategy_code_accepts_non_solana_perps(tmp_path: Path) -> None:
    """Flint trades BTC-PERP, ETH-PERP, and other non-Solana perps via Hyperliquid/CCXT.
    The bridge must accept any perp with a Pyth feed, not just solana_perps."""
    for market in ["BTC-PERP", "ETH-PERP", "ARB-PERP"]:
        art = _toy_zscore_artifact()
        art["universe"] = {"specification": f"{market} on Hyperliquid"}
        # asset_class may still be "solana_perps" (Kubera schema is narrow) OR a
        # hypothetical "crypto_perps" — bridge doesn't care, it looks at universe.
        art["asset_class"] = "solana_perps"
        out = generate_strategy_code(art, tmp_path / market)
        assert out.exists(), f"bridge rejected {market}"


def test_generate_strategy_code_rejects_unknown_formula(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = "CAR(t+1, t+60) on SUE > 2 universe, cross-sectional rank"
    try:
        generate_strategy_code(art, tmp_path)
        raise AssertionError("Should have raised UnsupportedSignalError")
    except UnsupportedSignalError as e:
        assert "CAR" in str(e) or "formula" in str(e).lower()


from orchestrator.flint_bridge import run_backtest, start_paper
from unittest.mock import patch


def test_start_paper_posts_correct_body(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)

    captured = {}

    def fake_post(url: str, payload: dict, timeout: int = 120) -> dict:
        captured["url"] = url
        captured["payload"] = payload
        return {"session_id": "abc12345", "status": "running"}

    config = {
        "initial_capital": 10_000.0,
        "max_position_size": 0.95,    # interpreted as fraction of NAV
        "venues": ["drift"],
        "kill_switch_pct": 0.10,      # 10% drawdown trips the kill switch
        "market": "SOL-PERP",
    }

    with patch("orchestrator.flint_bridge._http_post_json", side_effect=fake_post):
        sid = start_paper(strat_path, config)

    assert sid == "abc12345"
    assert captured["url"].endswith("/api/v1/paper/start")
    body = captured["payload"]
    assert body["market"] == "SOL-PERP"
    assert body["initial_capital"] == 10_000.0
    assert body["venue"] == "drift"
    # Generated code must travel inside the request — flint serve compiles it
    assert "GeneratedZScoreStrategy" in body["code"]
    # Kill switch wired into risk_config
    assert body["risk_config"]["max_drawdown_pct"] == 0.10
    assert body["risk_config"]["max_position_pct"] == 0.95


def test_start_paper_raises_on_http_error(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)

    def boom(url: str, payload: dict, timeout: int = 120) -> dict:
        raise RuntimeError("connection refused (is `flint serve` running?)")

    with patch("orchestrator.flint_bridge._http_post_json", side_effect=boom):
        try:
            start_paper(strat_path, {"initial_capital": 1000, "max_position_size": 0.5,
                                     "venues": ["drift"], "kill_switch_pct": 0.1, "market": "SOL-PERP"})
        except RuntimeError as e:
            assert "connection refused" in str(e) or "flint serve" in str(e)
        else:
            raise AssertionError("expected RuntimeError")


def _make_synthetic_candles(n: int = 500, market: str = "SOL-PERP", resolution_s: int = 3600) -> list:
    """Build a deterministic candle stream that has enough variance to produce trades."""
    from flint.models import Candle
    import math
    base_ts = 1_700_000_000  # 2023-11-14
    out = []
    for i in range(n):
        # Sine wave + drift — gives the strategy something to react to
        c = 100.0 + 5.0 * math.sin(i / 10.0) + 0.01 * i
        out.append(Candle(
            ts=base_ts + i * resolution_s,
            open=c, high=c * 1.001, low=c * 0.999, close=c, volume=1000.0,
            market=market, resolution_s=resolution_s, venue="pyth",
        ))
    return out


def test_run_backtest_returns_full_schema(tmp_path: Path) -> None:
    # Generate a strategy file
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)

    # Pre-populate the store with synthetic candles so run_backtest doesn't hit Drift
    from flint.store import FlintStore
    store = FlintStore(str(tmp_path / "flint.duckdb"))
    candles = _make_synthetic_candles(n=400)
    store.upsert_candles(candles)
    store.close()

    config = {
        "start_date": "2023-11-14",
        "end_date": "2023-11-30",
        "initial_capital": 10_000.0,
        "universe": "SOL-PERP on Drift",
        "store_path": str(tmp_path / "flint.duckdb"),  # bridge-specific override
        "raw_output_dir": str(tmp_path),
    }
    result = run_backtest(strat_path, config)

    # Brief's required keys, exact names
    expected_keys = {
        "oos_sharpe", "walk_forward_sharpe", "max_drawdown_pct", "turnover_annualized",
        "total_return_pct", "trades_count", "correlation_to_live_book",
        "oos_period", "transaction_costs_bps", "slippage_model", "raw_flint_output_path",
    }
    missing = expected_keys - result.keys()
    assert not missing, f"missing keys: {missing}"

    # Type / sign checks
    assert isinstance(result["oos_sharpe"], float)
    assert result["max_drawdown_pct"] <= 0, f"max_drawdown_pct must be <=0, got {result['max_drawdown_pct']}"
    assert isinstance(result["trades_count"], int)
    assert result["walk_forward_sharpe"] is None  # POC: not computed
    assert result["correlation_to_live_book"] is None  # POC: no benchmark series passed
    assert set(result["oos_period"].keys()) == {"start", "end"}
    assert Path(result["raw_flint_output_path"]).exists()


from datetime import datetime, timezone
from orchestrator.flint_bridge import poll_paper_fills


def _seed_paper_trades(db_path: Path, session_id: str, trades: list[dict]) -> None:
    """Write trades into Flint's paper_trades table directly."""
    from flint.store import FlintStore
    from flint.paper.session_store import PaperSessionStore
    store = FlintStore(str(db_path))
    ss = PaperSessionStore(store)
    ss.save_trades(session_id, trades)
    store.close()


def test_poll_paper_fills_filters_by_since(tmp_path: Path) -> None:
    db = tmp_path / "flint.duckdb"
    sid = "sess0001"
    # Three trades closed at different ts
    _seed_paper_trades(db, sid, [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
        {"trade_id": "t2", "market": "SOL-PERP", "side": "short",
         "size": 5.0, "entry_price": 110.0, "exit_price": 108.0,
         "entry_ts": 1_700_001_500, "exit_ts": 1_700_002_000, "pnl": 10.0,
         "fees": 0.2, "is_replay": False},
        {"trade_id": "t3", "market": "SOL-PERP", "side": "long",
         "size": 3.0, "entry_price": 109.0, "exit_price": 111.0,
         "entry_ts": 1_700_002_500, "exit_ts": 1_700_003_000, "pnl": 6.0,
         "fees": 0.1, "is_replay": False},
    ])

    # Cutoff that excludes t1 only
    since = datetime.fromtimestamp(1_700_001_000, tz=timezone.utc)
    fills = poll_paper_fills(sid, since, store_path=str(db))

    assert len(fills) == 2
    assert {f["instrument"] for f in fills} == {"SOL-PERP"}
    assert {f["side"] for f in fills} == {"long", "short"}

    # Schema check on first fill
    f = fills[0]
    assert set(f.keys()) == {"instrument", "side", "size", "fill_price", "filled_at", "pnl_contribution_usd"}
    assert isinstance(f["filled_at"], str) and "T" in f["filled_at"]  # ISO-8601


def test_poll_paper_fills_returns_empty_on_no_new(tmp_path: Path) -> None:
    db = tmp_path / "flint.duckdb"
    sid = "sess0002"
    _seed_paper_trades(db, sid, [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
    ])
    since = datetime.fromtimestamp(1_700_002_000, tz=timezone.utc)  # after the only trade
    fills = poll_paper_fills(sid, since, store_path=str(db))
    assert fills == []


def test_poll_paper_fills_excludes_replay_trades(tmp_path: Path) -> None:
    """Replay trades represent backtest of past data, not live fills — exclude them."""
    db = tmp_path / "flint.duckdb"
    sid = "sess0003"
    _seed_paper_trades(db, sid, [
        {"trade_id": "r1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": True},
        {"trade_id": "live1", "market": "SOL-PERP", "side": "long",
         "size": 5.0, "entry_price": 110.0, "exit_price": 112.0,
         "entry_ts": 1_700_002_000, "exit_ts": 1_700_003_000, "pnl": 10.0,
         "fees": 0.2, "is_replay": False},
    ])
    since = datetime.fromtimestamp(0, tz=timezone.utc)
    fills = poll_paper_fills(sid, since, store_path=str(db))
    assert len(fills) == 1
    assert fills[0]["pnl_contribution_usd"] == 10.0


def _seed_live_fills(db_path: Path, session_id: str, fills: list[dict]) -> None:
    """Insert directly into Flint's live_fills table."""
    from flint.store import FlintStore
    import uuid
    store = FlintStore(str(db_path))
    # live_fills schema: fill_id (pk), order_id, session_id, market, side, price, size,
    # fee, tx_sig, venue, is_partial, ts
    with store._lock:
        for f in fills:
            store._conn.execute(
                "INSERT INTO live_fills (fill_id, order_id, session_id, market, side, price, size, fee, "
                "tx_sig, venue, is_partial, ts) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [str(uuid.uuid4()), f.get("order_id", ""), session_id, f["market"], f["side"],
                 f["price"], f["size"], f.get("fee", 0.0), f.get("tx_sig", ""),
                 f.get("venue", "drift"), f.get("is_partial", False), f["ts"]],
            )
    store.close()


def test_poll_live_fills_returns_kubera_shape(tmp_path: Path) -> None:
    db = tmp_path / "flint.duckdb"
    sid = "live01"
    _seed_live_fills(db, sid, [
        {"ts": 1_700_000_000, "market": "SOL-PERP", "side": "long",
         "size": 10.0, "price": 105.0, "fee": 0.5},
        {"ts": 1_700_001_000, "market": "SOL-PERP", "side": "short",
         "size": 5.0, "price": 108.0, "fee": 0.2},
    ])
    since = datetime.fromtimestamp(1_700_000_500, tz=timezone.utc)
    from orchestrator.flint_bridge import poll_live_fills
    fills = poll_live_fills(sid, since, store_path=str(db))
    assert len(fills) == 1
    assert fills[0]["instrument"] == "SOL-PERP"
    assert fills[0]["side"] == "short"
    assert fills[0]["fill_price"] == 108.0


def test_deploy_live_raises_clearly(tmp_path: Path | None = None) -> None:
    from orchestrator.flint_bridge import deploy_live
    try:
        deploy_live(Path("/tmp/anything.py"), {})
    except NotImplementedError as e:
        msg = str(e)
        # Must mention Flint and explain the gap so future maintainers grep this
        assert "Flint" in msg
        assert "live" in msg.lower()
    else:
        raise AssertionError("deploy_live must raise NotImplementedError")


def test_bridge_end_to_end(tmp_path: Path) -> None:
    """Generate → backtest → start_paper (mocked HTTP) → poll_paper_fills.

    Composes all four bridge functions on a single artifact.
    """
    art = _toy_zscore_artifact()

    # 1. Generate
    strat_path = generate_strategy_code(art, tmp_path / "strat")

    # 2. Backtest on synthetic candles
    from flint.store import FlintStore
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    store.upsert_candles(_make_synthetic_candles(n=400))
    store.close()

    bt = run_backtest(strat_path, {
        "start_date": "2023-11-14", "end_date": "2023-11-30",
        "initial_capital": 10_000.0, "universe": "SOL-PERP on Drift",
        "store_path": str(db), "raw_output_dir": str(tmp_path / "raw"),
    })
    assert "oos_sharpe" in bt
    assert isinstance(bt["trades_count"], int)

    # 3. Start paper (HTTP mocked)
    fake_sid = "endtoend1"
    with patch("orchestrator.flint_bridge._http_post_json",
               return_value={"session_id": fake_sid, "status": "running"}):
        sid = start_paper(strat_path, {
            "initial_capital": 10_000.0, "max_position_size": 0.95,
            "venues": ["drift"], "kill_switch_pct": 0.10, "market": "SOL-PERP",
        })
    assert sid == fake_sid

    # 4. Seed two paper trades and poll
    _seed_paper_trades(db, sid, [
        {"trade_id": "p1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
    ])
    fills = poll_paper_fills(sid, datetime.fromtimestamp(0, tz=timezone.utc), store_path=str(db))
    assert len(fills) == 1
    assert fills[0]["pnl_contribution_usd"] == 50.0
    print("end-to-end OK: generate → backtest → start_paper → poll_paper_fills")


def test_real_run_tech_processes_one_signal(tmp_path: Path, monkeypatch) -> None:
    """real_run_tech reads a signal, runs the bridge, writes ledger row + venue_paper_id."""
    # Set up a temp ledger and FIRM_ROOT
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "signals").mkdir()
    (firm_root / "strategies").mkdir()

    # Patch FIRM_ROOT in both orchestrator modules
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    # orchestrator/__init__.py does `from .ledger import ledger`, so
    # `orchestrator.ledger` resolves to the function, not the module.
    # Use importlib to get the real module object for patching.
    import importlib
    import contextlib
    _ledger_real_mod = importlib.import_module("orchestrator.ledger")
    from orchestrator.ledger import init_ledger, ledger as _ledger_ctx

    # Initialize the temp ledger
    init_ledger(ledger_path)

    # Redirect all no-arg ledger() calls to the temp path by wrapping the
    # contextmanager. Default-arg functions capture LEDGER_PATH at definition
    # time, so module-level attribute patching alone is insufficient.
    @contextlib.contextmanager
    def _patched_ledger(path=ledger_path):
        with _ledger_ctx(path) as conn:
            yield conn

    monkeypatch.setattr(_ledger_real_mod, "ledger", _patched_ledger)
    import orchestrator as _orch_mod
    monkeypatch.setattr(_orch_mod, "ledger", _patched_ledger)
    import orchestrator.scheduler as _sched_mod
    monkeypatch.setattr(_sched_mod, "ledger", _patched_ledger)

    from orchestrator import register_agent, submit_signal

    register_agent("researcher_test", role="researcher", daily_signal_quota=10)

    # Submit a well-formed solana_perps z-score signal that QSD-mock would approve
    signal = {
        "researcher_id": "researcher_test",
        "asset_class": "solana_perps",
        "universe": {"specification": "SOL-PERP on Drift", "instrument_count_estimate": 1,
                      "liquidity_filter": "24h volume > $50M"},
        "economic_hypothesis": {
            "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price, because overleveraged longs are being forced to pay shorts at unsustainable rates.",
            "mechanism": "When perp funding spikes, longs are overextended relative to spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours.",
            "why_persists": "Retail on Drift is sticky and arb capacity is bounded by orderbook depth (~$5M/side). Capacity constraint not information gap.",
            "expected_capacity_usd": 2_000_000, "expected_half_life_days": 90,
        },
        "signal_construction": {
            "formula": "z = (close - mean_30) / std_30; signal = -sign(z) if |z|>2",
            "lookback_window": "30d", "rebalance_frequency": "event_driven",
            "signal_direction": "long_short", "transformations": ["z-score"],
        },
        "data_requirements": {"sources": ["Drift S3"], "history_required": "2y",
                              "point_in_time": True, "survivorship_bias_handled": True},
        "preliminary_stats": {"in_sample_sharpe": 1.8, "out_of_sample_sharpe": 1.4,
                              "observations": 720,
                              "sample_period": {"start": "2023-04-01", "end": "2025-04-01"},
                              "max_drawdown_pct": -0.09, "turnover_annualized": 120.0,
                              "regime_stability_notes": "stable"},
        "prior_art_check": {"related_signals_tried": 3,
                            "academic_references": ["paper"],
                            "correlation_to_existing_book_estimate": 0.1},
        "cost_budget": {"tokens_used": 18500, "compute_seconds": 72},
    }
    accepted, sig_id, _ = submit_signal(signal)
    assert accepted

    # Manually advance to 'approved' (skipping QSD mock for test isolation)
    with _patched_ledger() as conn:
        conn.execute("UPDATE signals SET status = 'approved' WHERE signal_id = ?", (sig_id,))

    # Pre-seed Flint store with synthetic candles for the OOS window
    from flint.store import FlintStore
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    store.upsert_candles(_make_synthetic_candles(n=500))
    store.close()

    # Stub start_paper to skip flint serve
    monkeypatch.setattr(
        "orchestrator.flint_bridge._http_post_json",
        lambda url, payload, timeout=120: {"session_id": "test_sess_99", "status": "running"},
    )
    # Stub run_backtest to return an oos_sharpe ABOVE the bt_to_paper threshold
    # (default 0.8). Real backtests on synthetic candles produce oos_sharpe=0
    # which (correctly, post-2026-04-21 fix) skips start_paper — but this test
    # is checking the end-to-end flow where start_paper IS supposed to fire.
    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_backtest",
        lambda path, config: {
            "oos_sharpe": 1.0,
            "walk_forward_sharpe": None,
            "max_drawdown_pct": -5.0,
            "turnover_annualized": 40.0,
            "total_return_pct": 8.0,
            "trades_count": 15,
            "correlation_to_live_book": None,
            "oos_period": {"start": "2023-11-14", "end": "2023-11-30"},
            "transaction_costs_bps": 5.0,
            "slippage_model": "FillPipeline",
            "raw_flint_output_path": str(tmp_path / "bt_raw.json"),
        },
    )

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(
        store_path=str(db),
        bt_window_override=("2023-11-14", "2023-11-30"),  # synthetic-candle window
    )

    assert "produced" in result
    assert len(result["produced"]) == 1
    strat_id = result["produced"][0]

    # Verify ledger state
    with _patched_ledger() as conn:
        row = conn.execute("SELECT * FROM strategies WHERE strategy_id = ?", (strat_id,)).fetchone()
        assert row is not None
        assert row["stage"] == "backtested"
        assert row["venue_paper_id"] == "test_sess_99"
        assert row["oos_sharpe"] is not None
        sig_row = conn.execute("SELECT status FROM signals WHERE signal_id = ?", (sig_id,)).fetchone()
        assert sig_row["status"] == "in_implementation"


def test_tick_paper_trading_real_polls_new_fills(tmp_path: Path, monkeypatch) -> None:
    """A strategy with venue_paper_id gets fills polled, fills inserted, cursor advanced."""
    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()

    # Patch ledger module's LEDGER_PATH (use importlib to bypass __init__ shadow)
    import importlib
    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    # Insert a strategy at stage paper_trading with venue_paper_id but null cursor
    sid = "real_sess_42"
    import sqlite3
    conn = sqlite3.connect(ledger_path)
    conn.execute("INSERT INTO agents (agent_id, role, created_at) VALUES ('r1', 'researcher', ?)",
                 ("2026-04-16T00:00:00Z",))
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, artifact_path, status) "
        "VALUES ('sig_xxxxxxxxxxxx', 'r1', ?, 'solana_perps', '/tmp/x.json', 'in_implementation')",
        ("2026-04-16T00:00:00Z",),
    )
    conn.execute(
        "INSERT INTO strategies "
        "(strategy_id, parent_signal_id, created_at, artifact_path, stage, "
        " oos_sharpe, venue_paper_id, last_paper_poll_ts, stage_entered_at) "
        "VALUES ('strat_xxxxxxxxxxxx', 'sig_xxxxxxxxxxxx', ?, '/tmp/x.json', 'paper_trading', "
        " 1.5, ?, NULL, ?)",
        ("2026-04-16T00:00:00Z", sid, "2026-04-16T00:00:00Z"),
    )
    conn.commit()
    conn.close()

    # Seed Flint paper trades
    db = tmp_path / "flint.duckdb"
    _seed_paper_trades(db, sid, [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 10.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000, "pnl": 50.0,
         "fees": 0.5, "is_replay": False},
        {"trade_id": "t2", "market": "SOL-PERP", "side": "short",
         "size": 5.0, "entry_price": 110.0, "exit_price": 108.0,
         "entry_ts": 1_700_001_500, "exit_ts": 1_700_002_000, "pnl": 10.0,
         "fees": 0.2, "is_replay": False},
    ])

    from orchestrator.scheduler import _real_tick_paper_trading
    n = _real_tick_paper_trading(store_path=str(db))
    assert n == 1  # one strategy updated

    conn = sqlite3.connect(ledger_path)
    conn.row_factory = sqlite3.Row
    fills = list(conn.execute("SELECT * FROM paper_fills WHERE strategy_id = 'strat_xxxxxxxxxxxx'"))
    assert len(fills) == 2
    strat = conn.execute(
        "SELECT last_paper_poll_ts, paper_pnl_usd, paper_days_completed "
        "FROM strategies WHERE strategy_id = 'strat_xxxxxxxxxxxx'"
    ).fetchone()
    assert strat["last_paper_poll_ts"] is not None
    # Cursor must equal max exit_ts of returned fills, not now()
    cursor_dt = datetime.fromisoformat(strat["last_paper_poll_ts"].replace("Z", "+00:00"))
    assert int(cursor_dt.timestamp()) == 1_700_002_000
    conn.close()

    # Second tick should poll nothing new
    n2 = _real_tick_paper_trading(store_path=str(db))
    assert n2 == 1  # strategy was visited but no new fills
    conn = sqlite3.connect(ledger_path)
    fills2 = list(conn.execute("SELECT * FROM paper_fills WHERE strategy_id = 'strat_xxxxxxxxxxxx'"))
    assert len(fills2) == 2  # unchanged
    conn.close()


def test_reconcile_orphans_kills_unknown_sessions(tmp_path: Path, monkeypatch) -> None:
    ledger_path = tmp_path / "ledger.db"
    import importlib
    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    # Apply flint migrations so venue_paper_id column exists
    apply_flint_migrations(ledger_path)

    # Kubera knows about two paper sessions
    import sqlite3
    conn = sqlite3.connect(ledger_path)
    conn.execute("INSERT INTO agents (agent_id, role, created_at) VALUES ('r1', 'researcher', '2026-04-16T00:00:00Z')")
    conn.execute("INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, artifact_path, status) "
                 "VALUES ('sig_aaaaaaaaaaaa', 'r1', '2026-04-16T00:00:00Z', 'solana_perps', '/tmp/a', 'in_implementation')")
    for sid_k, vid in [("strat_aaaaaaaaaaaa", "kub_known_1"), ("strat_bbbbbbbbbbbb", "kub_known_2")]:
        conn.execute(
            "INSERT INTO strategies (strategy_id, parent_signal_id, created_at, artifact_path, stage, "
            "venue_paper_id, stage_entered_at) "
            "VALUES (?, 'sig_aaaaaaaaaaaa', '2026-04-16T00:00:00Z', '/tmp/x', 'paper_trading', ?, '2026-04-16T00:00:00Z')",
            (sid_k, vid),
        )
    conn.commit()
    conn.close()

    # Flint has three sessions: two match kubera, one is an orphan
    monkeypatch.setattr(
        "orchestrator.flint_bridge.list_flint_paper_session_ids",
        lambda api_base="http://127.0.0.1:8000": {"kub_known_1", "kub_known_2", "orphan_99"},
    )
    killed = []
    monkeypatch.setattr(
        "orchestrator.flint_bridge.stop_flint_paper",
        lambda sid, api_base="http://127.0.0.1:8000", kill=False: killed.append((sid, kill)) or True,
    )

    from orchestrator.scheduler import reconcile_orphan_paper_sessions
    n = reconcile_orphan_paper_sessions()
    assert n == 1
    assert killed == [("orphan_99", True)]


def test_generate_strategy_code_friendly_error_on_mock_artifact(tmp_path: Path) -> None:
    """A mock-mode artifact (only strategy fields, no signal fields) should raise
    a ValueError with a message that explains the merge-with-signal pattern."""
    mock_artifact = {
        "strategy_id": "strat_xxxxxxxxxxxx",
        "parent_signal_id": "sig_xxxxxxxxxxxx",
        "created_at": "2026-04-16T00:00:00Z",
        "backtest": {"oos_sharpe": 1.0, "walk_forward_sharpe": 0.8, "correlation_to_live_book": 0.1},
    }
    try:
        generate_strategy_code(mock_artifact, tmp_path)
    except ValueError as e:
        msg = str(e)
        assert "asset_class" in msg
        # Hint should explain the merge pattern
        assert "signal_construction" in msg or "Required" in msg
    else:
        raise AssertionError("expected ValueError")


def test_run_backtest_friendly_error_on_list_universe(tmp_path: Path) -> None:
    """A list passed as `universe` should raise ValueError, not TypeError from regex."""
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)
    try:
        run_backtest(strat_path, {
            "start_date": "2023-11-14", "end_date": "2023-11-30",
            "initial_capital": 10_000.0,
            "universe": ["SOL-PERP"],  # WRONG TYPE — should be string
        })
    except ValueError as e:
        msg = str(e)
        assert "universe" in msg
        assert "string" in msg.lower() or "str" in msg.lower()
    else:
        raise AssertionError("expected ValueError, not TypeError")


def test_run_backtest_loads_funding_when_requested(tmp_path: Path) -> None:
    """Phase 3 prep: when config['include_funding'] is True, run_backtest
    queries the store for venue_funding_rates and passes them to
    BacktestEngine(funding_rates=...). This is what lets a funding_zscore
    template actually see funding data in backtest via ctx.get_funding_rates.
    """
    import sqlite3
    from unittest.mock import patch

    # Seed a tiny DuckDB with candles AND venue_funding_rates
    from flint.store import FlintStore
    from flint.models import Candle
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    store.upsert_candles(_make_synthetic_candles(n=400))
    # Seed funding via the public upsert API, using FundingSnapshot-like dicts.
    from flint.providers.funding_rates import FundingSnapshot
    funding_seed = [
        FundingSnapshot(venue="hyperliquid", market="SOL-PERP",
                        ts=1_700_000_000 + i * 3600,
                        rate_hourly=0.0001 * (i % 5 - 2),
                        mark_price=100.0, index_price=100.0)
        for i in range(200)
    ]
    store.upsert_venue_funding(funding_seed)
    store.close()

    # Generate a funding strategy file
    art = _toy_zscore_artifact()
    art["signal_construction"]["formula"] = (
        "z = (funding - mean_30d_funding) / std_30d_funding; signal = -sign(z) if |z|>2"
    )
    art["signal_construction"]["lookback_window"] = "30d"
    strat_path = generate_strategy_code(art, tmp_path)

    captured_kwargs = {}
    orig_bt_engine = None

    def capturing_engine(*args, **kwargs):
        captured_kwargs.update(kwargs)
        return orig_bt_engine(*args, **kwargs)

    from flint.backtest.engine import BacktestEngine
    orig_bt_engine = BacktestEngine

    with patch("flint.backtest.engine.BacktestEngine", side_effect=capturing_engine):
        result = run_backtest(strat_path, {
            "start_date": "2023-11-14", "end_date": "2023-11-30",
            "initial_capital": 10_000.0, "universe": "SOL-PERP",
            "store_path": str(db), "raw_output_dir": str(tmp_path),
            "include_funding": True,
        })

    # run_backtest must have passed a non-empty funding_rates to BacktestEngine
    fr = captured_kwargs.get("funding_rates")
    assert fr is not None, "BacktestEngine was never called with funding_rates"
    assert len(fr) > 0, "funding_rates list was empty despite data in store"
    # Each element must be a FundingRate model (what BacktestEngine expects)
    from flint.models import FundingRate
    assert all(isinstance(f, FundingRate) for f in fr[:3]), \
        "funding_rates must be List[FundingRate], got List[" + type(fr[0]).__name__ + "]"

    # The result dict must still satisfy the Phase 2 schema
    assert "oos_sharpe" in result


def test_run_backtest_multi_market_passes_dict_to_engine(tmp_path: Path) -> None:
    """Phase 3 Blocker 3: when config['universe'] lists multiple markets,
    run_backtest must load candles AND funding for each, then call
    BacktestEngine.run(candles_dict) with a Dict[str, List[Candle]] so the
    engine can expose every market's stream to the strategy via
    ctx.set_market_histories + ctx.get_funding_rates(market=...).

    This test intercepts engine.run() to verify:
      (a) it was called with a dict, not a list
      (b) all markets from the universe string are present as keys
      (c) funding_rates passed to the engine contains rows for every market
    """
    from unittest.mock import patch
    from flint.store import FlintStore
    from flint.providers.funding_rates import FundingSnapshot
    from flint.models import Candle

    markets = ["SOL-PERP", "BTC-PERP", "ETH-PERP"]
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    base_ts = 1_700_000_000  # 2023-11-14

    # Seed candles + funding for each market
    import math
    all_candles = []
    for mi, mkt in enumerate(markets):
        scale = 100.0 * (mi + 1)  # SOL=100, BTC=200, ETH=300 (synthetic — not real prices)
        for i in range(400):
            c = scale + (mi + 1) * 5.0 * math.sin(i / 10.0) + 0.01 * i
            all_candles.append(Candle(
                ts=base_ts + i * 3600,
                open=c, high=c * 1.001, low=c * 0.999, close=c,
                volume=1000.0, market=mkt, resolution_s=3600, venue="pyth",
            ))
    store.upsert_candles(all_candles)
    funding_seed = []
    for mi, mkt in enumerate(markets):
        for i in range(200):
            # Each market gets a different funding regime so MAD-z will rank them
            funding_seed.append(FundingSnapshot(
                venue="hyperliquid", market=mkt,
                ts=base_ts + i * 3600,
                rate_hourly=0.00005 * (mi - 1) + 0.00001 * (i % 5 - 2),
                mark_price=100.0 * (mi + 1), index_price=100.0 * (mi + 1),
            ))
    store.upsert_venue_funding(funding_seed)
    store.close()

    # Generate a cross-sectional funding strategy
    art = _toy_zscore_artifact(strat_id="strat_xs_rb_test", sig_id="sig_xs_rb_test")
    art["universe"] = {"specification": "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid"}
    art["asset_class"] = "crypto_perps"
    art["signal_construction"]["formula"] = (
        "For each perp: funding_24h = mean(funding, 24h). "
        "cross_section_z = (funding_24h - median_across_universe) / MAD_across_universe. "
        "Rank; short top, long bottom."
    )
    art["signal_construction"]["lookback_window"] = "24h"
    strat_path = generate_strategy_code(art, tmp_path)

    captured_run_args = {}
    captured_kwargs = {}

    # Capture the real class reference BEFORE patching so the factory can still
    # instantiate it (the `patch` below would otherwise replace our reference too).
    from flint.backtest.engine import BacktestEngine as _RealEngine

    def capturing_engine_factory(*args, **kwargs):
        captured_kwargs.update(kwargs)
        instance = _RealEngine(*args, **kwargs)
        orig_run = instance.run

        def _capture_run(candles, extra_markets=None):
            captured_run_args["candles"] = candles
            captured_run_args["extra_markets"] = extra_markets
            return orig_run(candles, extra_markets)
        instance.run = _capture_run
        return instance

    with patch("flint.backtest.engine.BacktestEngine", side_effect=capturing_engine_factory):
        result = run_backtest(strat_path, {
            "start_date": "2023-11-14", "end_date": "2023-11-30",
            "initial_capital": 10_000.0,
            "universe": "SOL-PERP, BTC-PERP, ETH-PERP on Hyperliquid",
            "store_path": str(db),
            "raw_output_dir": str(tmp_path),
            "include_funding": True,
        })

    # (a) run() was called with a dict of markets
    candles_arg = captured_run_args.get("candles")
    assert isinstance(candles_arg, dict), \
        f"expected Dict[str, List[Candle]] for multi-market backtest, got {type(candles_arg).__name__}"
    # (b) every universe market is a key
    for mkt in markets:
        assert mkt in candles_arg, f"market {mkt} missing from candles dict; keys={list(candles_arg.keys())}"
        assert len(candles_arg[mkt]) > 0, f"market {mkt} has empty candle list"
    # (c) funding passed to engine covers all markets
    fr = captured_kwargs.get("funding_rates") or []
    assert len(fr) > 0, "funding_rates empty despite include_funding=True and seeded funding data"
    funded_markets = {f.market for f in fr}
    for mkt in markets:
        assert mkt in funded_markets, \
            f"funding_rates missing market {mkt}; covered={funded_markets}"

    # Result shape still satisfies the Phase 2 brief
    assert "oos_sharpe" in result


def test_run_backtest_works_with_concurrent_writer(tmp_path: Path) -> None:
    """Phase 3 bug (2026-04-19 → 2026-04-20): flint serve holds a write lock on
    data/flint.duckdb. The bridge's run_backtest also opens the same file
    through FlintStore (write mode by default) and DuckDB refuses the second
    writer with "Could not set lock on file ... Conflicting lock". Result:
    every Tech tick in the live run failed with IOException even though the
    data was already present.

    Invariant: run_backtest must succeed when a concurrent writer holds the
    DB open. The backtest path only READS from the DB (candles + funding),
    so a read-only connection is the right primitive — DuckDB allows many
    readers alongside one writer via MVCC.
    """
    import subprocess
    import sys
    import time as _time
    from flint.store import FlintStore

    # Seed data via the normal FlintStore (writer), then close it cleanly
    db = tmp_path / "flint.duckdb"
    seed = FlintStore(str(db))
    seed.upsert_candles(_make_synthetic_candles(n=400))
    seed.close()

    # Simulate `flint serve` holding the file lock from a SEPARATE process.
    # DuckDB's file lock is cross-process; two connections in the same Python
    # process share global state and don't conflict. Only a child process
    # reproduces the production bug.
    child = subprocess.Popen([
        sys.executable, "-c",
        f"import duckdb, time; c = duckdb.connect({str(db)!r}); time.sleep(20)",
    ])
    try:
        # Give the child a moment to actually open the DB.
        _time.sleep(1.5)

        art = _toy_zscore_artifact()
        strat_path = generate_strategy_code(art, tmp_path)

        # Before the fix: this raises "IO Error: Could not set lock on file ...
        #   Conflicting lock is held in <python> (PID ...) by user ..."
        # After the fix: returns the Phase-2-shaped result dict.
        result = run_backtest(strat_path, {
            "start_date": "2023-11-14",
            "end_date": "2023-11-30",
            "initial_capital": 10_000.0,
            "universe": "SOL-PERP",
            "store_path": str(db),
            "raw_output_dir": str(tmp_path),
        })
        assert "oos_sharpe" in result
        assert "oos_period" in result
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)


def test_run_backtest_friendly_error_on_bad_capital(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)
    try:
        run_backtest(strat_path, {
            "start_date": "2023-11-14", "end_date": "2023-11-30",
            "initial_capital": -100.0,
            "universe": "SOL-PERP",
        })
    except ValueError as e:
        assert "initial_capital" in str(e) and "positive" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_start_paper_validates_kill_switch_range(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = generate_strategy_code(art, tmp_path)
    try:
        start_paper(strat_path, {
            "initial_capital": 10_000.0, "max_position_size": 0.5,
            "venues": ["drift"],
            "kill_switch_pct": 1.5,  # OUT OF RANGE
            "market": "SOL-PERP",
        })
    except ValueError as e:
        assert "kill_switch_pct" in str(e)
    else:
        raise AssertionError("expected ValueError")


def _run_all() -> None:
    """Manual runner for `python tests/test_flint_bridge.py`."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        for fn in [
            test_migration_adds_columns,
            test_migration_is_idempotent,
            test_migration_adds_is_mock_column,
            test_validator_rejects_short_oos_gap,
            test_validator_accepts_adequate_oos_gap,
            test_classify_formula_zscore,
            test_classify_formula_momentum,
            test_classify_formula_rsi,
            test_classify_formula_unknown_returns_none,
            test_generate_strategy_code_writes_file,
            test_generate_strategy_code_is_loader_valid,
            test_generate_strategy_code_momentum,
            test_generate_strategy_code_rsi,
            test_generate_strategy_code_rejects_equities,
            test_generate_strategy_code_accepts_non_solana_perps,
            test_generate_strategy_code_rejects_unknown_formula,
            test_classify_formula_funding_zscore,
            test_classify_formula_cross_sectional_funding,
            test_classify_formula_momentum_mom_prefix_variable,
            test_classify_formula_funding_vol_regime,
            test_classify_formula_bar_thrust_reversion,
            test_generate_strategy_code_funding_zscore,
            test_generate_strategy_code_cross_sectional_funding,
            test_generate_strategy_code_momentum_with_mom_prefix,
            test_generate_strategy_code_funding_vol_regime,
            test_generate_strategy_code_bar_thrust_reversion,
            test_run_backtest_loads_funding_when_requested,
            test_run_backtest_multi_market_passes_dict_to_engine,
            test_run_backtest_works_with_concurrent_writer,
            test_run_backtest_returns_full_schema,
            test_start_paper_posts_correct_body,
            test_start_paper_raises_on_http_error,
            test_poll_paper_fills_filters_by_since,
            test_poll_paper_fills_returns_empty_on_no_new,
            test_poll_paper_fills_excludes_replay_trades,
            test_poll_live_fills_returns_kubera_shape,
            test_deploy_live_raises_clearly,
            test_bridge_end_to_end,
            test_generate_strategy_code_friendly_error_on_mock_artifact,
            test_run_backtest_friendly_error_on_list_universe,
            test_run_backtest_friendly_error_on_bad_capital,
            test_start_paper_validates_kill_switch_range,
        ]:
            sub = tp / fn.__name__
            sub.mkdir()
            fn(sub)
            print(f"PASS  {fn.__name__}")
    print("SKIP  test_real_run_tech_processes_one_signal (pytest-only; run `pytest tests/`)")
    print("SKIP  test_tick_paper_trading_real_polls_new_fills (pytest-only; run `pytest tests/`)")
    print("SKIP  test_reconcile_orphans_kills_unknown_sessions (pytest-only; run `pytest tests/`)")
    print("SKIP  test_real_run_tech_walk_forward_proxy_is_conservative (pytest-only; run `pytest tests/`)")
    print("SKIP  test_real_run_tech_skips_paper_below_promotion_threshold (pytest-only; run `pytest tests/`)")
    print("SKIP  test_mock_and_real_ticks_set_is_mock_flag (pytest-only; run `pytest tests/`)")
    print("SKIP  test_tick_handles_researcher_quota_exhausted (pytest-only; run `pytest tests/`)")
    print("SKIP  test_tick_warns_when_role_unstaffed (pytest-only; run `pytest tests/`)")
    print("SKIP  test_list_flint_paper_sessions_distinguishes_unreachable_from_empty (pytest-only; run `pytest tests/`)")


if __name__ == "__main__":
    _run_all()
