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
from orchestrator.flint_bridge import apply_flint_migrations


# Phase A-4 (2026-04-21): bridge no longer ships generate_strategy_code or
# classify_formula or _render_*. Tests below that previously called
# generate_strategy_code(_toy_zscore_artifact(), tmp_path) now use this
# helper to materialize a valid Flint Strategy file. The strategy itself is
# generic — these tests aren't checking strategy semantics, just plumbing.
_TEST_STRATEGY_PY_CODE = '''
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class TestStrategy(Strategy):
    """Generic test strategy — buys above 30-bar trailing close, else sells."""

    def __init__(self, lookback: int = 30):
        self.lookback = lookback

    @property
    def name(self) -> str:
        return f"TestStrategy({self.lookback})"

    def reset(self) -> None:
        pass

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if len(history) < self.lookback:
            return Signal.HOLD
        past = history[-self.lookback].close
        if past <= 0:
            return Signal.HOLD
        return Signal.BUY if candle.close > past else Signal.SELL
'''


def _write_test_strategy_py(tmp_path: Path) -> Path:
    out = tmp_path / "strategy.py"
    out.write_text(_TEST_STRATEGY_PY_CODE)
    return out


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
    """venue_paper_id, venue_live_id, last_paper_poll_ts are now canonical
    (added 2026-04-25 after the ledger-wipe incident); apply_flint_migrations
    runs idempotently against ledgers that already have them."""
    db = _bare_ledger(tmp_path)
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


def test_strategies_table_has_strategy_name_column(tmp_path: Path) -> None:
    """User feedback (2026-04-22): 'for all future strats add a meaningful
    name to it'. Tech now persists the Strategy class's `name` property
    into a new `strategies.strategy_name TEXT` column. Migration must be
    idempotent (existing rows stay None; columnable to fill backwards
    later by re-loading the filed strategy.py)."""
    from orchestrator.ledger import apply_strategy_name_migration
    db = _bare_ledger(tmp_path)
    # strategy_name is now in canonical schema (2026-04-25); migration must
    # still run idempotently for older databases.
    apply_strategy_name_migration(db)
    post = _columns(db, "strategies")
    assert "strategy_name" in post
    apply_strategy_name_migration(db)  # idempotent


def test_real_run_tech_uses_venue_from_signal_universe(tmp_path: Path, monkeypatch) -> None:
    """2026-04-24: scheduler must honor the signal's declared execution
    venue. Hardcoding venues=['drift'] caused every paper session to silently
    run on Drift's DLOB (which is currently 503-ing), and the 10 live sessions
    had delivered zero candles in 37h as a result.

    Test with signal.universe.venues=['hyperliquid'] and assert the
    paper_config passed to start_paper uses hyperliquid."""
    import importlib
    import sqlite3
    import json as _j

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
    from orchestrator import register_agent
    register_agent("researcher_venue", role="researcher", daily_signal_quota=10)
    # Isolation from ambient flint state (item #21a): this test is about venue
    # selection, not the freshness gate — force the gate to fall open so a
    # live server on :8000 (or one absent) can't flip this test's outcome.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

    sig_id = "sig_venue_test01"
    sig_dir = firm_root / "signals" / sig_id
    sig_dir.mkdir(parents=True, exist_ok=True)
    strategy_py_path = sig_dir / "strategy.py"
    strategy_py_path.write_text(_TEST_STRATEGY_PY_CODE)
    sig = _j.loads(_json_dumps_minimal_signal(sig_id, "researcher_venue"))
    sig["universe"]["venues"] = ["hyperliquid"]
    signal_json_path = sig_dir / "signal.json"
    signal_json_path.write_text(_j.dumps(sig))

    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status, strategy_py_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sig_id, "researcher_venue", "2026-04-24T00:00:00Z", "crypto_perps",
         str(signal_json_path), "approved", str(strategy_py_path)),
    )
    conn.commit()
    conn.close()

    # Stub run_backtest to return an oos above the paper gate so start_paper
    # actually gets called.
    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_backtest",
        lambda path, config: {
            "oos_sharpe": 1.2, "walk_forward_sharpe": None,
            "max_drawdown_pct": -3.0, "turnover_annualized": 30.0,
            "total_return_pct": 5.0, "trades_count": 12,
            "correlation_to_live_book": None,
            "oos_period": {"start": "2025-10-01", "end": "2026-04-15"},
            "transaction_costs_bps": 5.0, "slippage_model": "FillPipeline",
            "raw_flint_output_path": str(path) + ".raw",
        },
    )

    captured = {}
    def _fake_start_paper(strat_path, config):
        captured["config"] = config
        return "session_hl_001"
    monkeypatch.setattr("orchestrator.flint_bridge.start_paper", _fake_start_paper)

    from orchestrator.scheduler import real_run_tech
    real_run_tech(
        store_path=str(tmp_path / "unused.duckdb"),
        bt_window_override=("2025-10-01", "2026-04-15"),
    )

    assert "config" in captured, "start_paper must be called when oos clears gate"
    assert captured["config"].get("venues") == ["hyperliquid"], \
        f"paper_config should use venues from signal; got {captured['config'].get('venues')!r}"


def test_real_run_tech_defaults_venue_to_hyperliquid_when_absent(tmp_path: Path, monkeypatch) -> None:
    """Backward-compat: older signals don't have universe.venues. Scheduler
    must default to hyperliquid — NEVER drift, which has been offline since
    the post-exploit period."""
    import importlib
    import sqlite3
    import json as _j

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
    from orchestrator import register_agent
    register_agent("researcher_nov", role="researcher", daily_signal_quota=10)
    # Isolation from ambient flint state (item #21a): not testing the
    # freshness gate — force it to fall open regardless of :8000's state.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

    sig_id = "sig_novenue_test01"
    sig_dir = firm_root / "signals" / sig_id
    sig_dir.mkdir(parents=True, exist_ok=True)
    strategy_py_path = sig_dir / "strategy.py"
    strategy_py_path.write_text(_TEST_STRATEGY_PY_CODE)
    # Old-style signal WITHOUT universe.venues.
    signal_json_path = sig_dir / "signal.json"
    signal_json_path.write_text(_json_dumps_minimal_signal(sig_id, "researcher_nov"))

    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status, strategy_py_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sig_id, "researcher_nov", "2026-04-24T00:00:00Z", "crypto_perps",
         str(signal_json_path), "approved", str(strategy_py_path)),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_backtest",
        lambda path, config: {
            "oos_sharpe": 1.2, "walk_forward_sharpe": None,
            "max_drawdown_pct": -3.0, "turnover_annualized": 30.0,
            "total_return_pct": 5.0, "trades_count": 12,
            "correlation_to_live_book": None,
            "oos_period": {"start": "2025-10-01", "end": "2026-04-15"},
            "transaction_costs_bps": 5.0, "slippage_model": "FillPipeline",
            "raw_flint_output_path": str(path) + ".raw",
        },
    )

    captured = {}
    def _fake_start_paper(strat_path, config):
        captured["config"] = config
        return "session_def_001"
    monkeypatch.setattr("orchestrator.flint_bridge.start_paper", _fake_start_paper)

    from orchestrator.scheduler import real_run_tech
    real_run_tech(
        store_path=str(tmp_path / "unused.duckdb"),
        bt_window_override=("2025-10-01", "2026-04-15"),
    )

    assert "config" in captured
    venues = captured["config"].get("venues")
    assert venues == ["hyperliquid"], \
        f"absent-venues should default to ['hyperliquid']; got {venues!r} (DRIFT IS DOWN — never fall back to it)"


def test_real_run_tech_persists_strategy_name(tmp_path: Path, monkeypatch) -> None:
    """real_run_tech now instantiates the researcher's Strategy class via
    Flint's loader and writes .name into strategies.strategy_name. The
    dashboard renders this name (e.g. 'CapitulationFade') alongside the
    opaque strategy_id."""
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

    from orchestrator import register_agent
    register_agent("researcher_named", role="researcher", daily_signal_quota=10)
    # Isolation from ambient flint state (item #21a): not testing the
    # freshness gate — force it to fall open regardless of :8000's state.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

    # Direct-code submission with a Strategy class whose .name returns
    # something distinctive we can grep for.
    sig_id = "sig_named_test01"
    sig_dir = firm_root / "signals" / sig_id
    sig_dir.mkdir(parents=True, exist_ok=True)
    strategy_py = '''
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class FooBarBaz(Strategy):
    @property
    def name(self) -> str:
        return "FooBarBaz-Distinctive-2026"
    def reset(self) -> None: pass
    def on_candle(self, candle, history, ctx=None):
        return Signal.HOLD
'''
    strategy_py_path = sig_dir / "strategy.py"
    strategy_py_path.write_text(strategy_py)
    signal_json_path = sig_dir / "signal.json"
    signal_json_path.write_text(_json_dumps_minimal_signal(sig_id, "researcher_named"))

    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status, strategy_py_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sig_id, "researcher_named", "2026-04-22T00:00:00Z", "crypto_perps",
         str(signal_json_path), "approved", str(strategy_py_path)),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_backtest",
        lambda path, config: {
            "oos_sharpe": 0.5, "walk_forward_sharpe": None,
            "max_drawdown_pct": -3.0, "turnover_annualized": 30.0,
            "total_return_pct": 5.0, "trades_count": 12,
            "correlation_to_live_book": None,
            "oos_period": {"start": "2025-10-01", "end": "2026-04-15"},
            "transaction_costs_bps": 5.0, "slippage_model": "FillPipeline",
            "raw_flint_output_path": str(path) + ".raw",
        },
    )

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(
        store_path=str(tmp_path / "unused.duckdb"),
        bt_window_override=("2025-10-01", "2026-04-15"),
    )
    assert len(result["produced"]) == 1
    strat_id = result["produced"][0]

    conn = sqlite3.connect(ledger_path)
    row = conn.execute(
        "SELECT strategy_name FROM strategies WHERE strategy_id = ?", (strat_id,)
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] == "FooBarBaz-Distinctive-2026", \
        f"strategy_name should be 'FooBarBaz-Distinctive-2026' (the .name property), got {row[0]!r}"


def test_killed_sessions_migration_creates_table(tmp_path: Path) -> None:
    """2026-04-23: the dashboard needs a record of killed paper sessions so
    operators can audit what was shut down and why. This migration adds a
    `killed_sessions` table with one row per kill. Idempotent."""
    from orchestrator.ledger import apply_killed_sessions_migration
    db = _bare_ledger(tmp_path)

    conn = sqlite3.connect(db)
    pre = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='killed_sessions'"
    ).fetchone()
    conn.close()
    assert pre is None, "killed_sessions table should not exist before migration"

    apply_killed_sessions_migration(db)

    cols = _columns(db, "killed_sessions")
    required = {
        "session_id", "strategy_id", "strategy_name", "market", "venue",
        "initial_capital", "final_equity", "final_pnl", "total_trades",
        "killed_at", "killed_by", "reason",
    }
    missing = required - cols
    assert not missing, f"killed_sessions missing columns: {missing}"

    # Idempotent: second call must not raise.
    apply_killed_sessions_migration(db)


def test_record_killed_session_persists_row(tmp_path: Path) -> None:
    """record_killed_session writes one row to killed_sessions with the
    given fields. Works for orphans (strategy_id=None)."""
    from orchestrator.ledger import apply_killed_sessions_migration, record_killed_session
    db = _bare_ledger(tmp_path)
    apply_killed_sessions_migration(db)

    record_killed_session(
        db,
        session_id="3e5df42f",
        strategy_id=None,  # orphan
        strategy_name="RSI(14)",
        market="SOL-PERP",
        venue="hyperliquid",
        initial_capital=10000.0,
        final_equity=4315.17,
        final_pnl=-3145.09,
        total_trades=425,
        killed_by="orphan_cleanup",
        reason="over-trading, 425 trades in 11h, kill switch never fired",
    )

    conn = sqlite3.connect(db)
    rows = conn.execute(
        "SELECT session_id, strategy_id, strategy_name, final_pnl, total_trades, killed_by "
        "FROM killed_sessions WHERE session_id = ?",
        ("3e5df42f",),
    ).fetchall()
    conn.close()

    assert len(rows) == 1, "exactly one row should be written"
    sid, strat_id, name, pnl, trades, killed_by = rows[0]
    assert sid == "3e5df42f"
    assert strat_id is None, "orphan sessions must allow NULL strategy_id"
    assert name == "RSI(14)"
    assert abs(pnl - (-3145.09)) < 0.01
    assert trades == 425
    assert killed_by == "orphan_cleanup"


def test_phase_a1_migration_adds_direct_code_columns(tmp_path: Path) -> None:
    """Phase A-1 (2026-04-21): signals table must gain `strategy_py_path` and
    `prelim_backtest_path` so researchers can submit a Flint Strategy class
    directly alongside signal.json. Migration must be idempotent."""
    from orchestrator.ledger import apply_phase_a1_migration
    db = _bare_ledger(tmp_path)

    # strategy_py_path / prelim_backtest_path are canonical (2026-04-25);
    # the migration must still run idempotently for older databases.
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
                      "venues": ["hyperliquid"], "liquidity_filter": "24h volume > $50M"},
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
                      "venues": ["hyperliquid"], "liquidity_filter": "n/a"},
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
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1, "venues": ["hyperliquid"]},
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


def test_real_run_tech_walk_forward_no_longer_uses_proxy(tmp_path: Path, monkeypatch) -> None:
    """SUPERSEDED 2026-04-22: the oos × 0.5 proxy is gone — replaced by
    real walk-forward (test_real_run_tech_uses_walk_forward_for_promotion
    covers the new behavior). This test now serves as a regression guard:
    if the proxy ever sneaks back in, the assertion fails.

    Setup: stub run_backtest to return oos=1.5 AND stub run_walk_forward
    to return median 0.42 (clearly different from 1.5 × 0.5 = 0.75).
    The persisted walk_forward_sharpe should be 0.42, NOT 0.75.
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
    # Isolation from ambient flint state (item #21a): not testing the
    # freshness gate — force it to fall open regardless of :8000's state.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

    from datetime import datetime, timezone, timedelta
    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    signal = {
        "researcher_id": "researcher_test", "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1,
                      "venues": ["hyperliquid"], "liquidity_filter": "24h volume > $50M"},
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
    accepted, sig_id, _ = submit_signal(signal, strategy_py_content=_TEST_STRATEGY_PY_CODE)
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
    # Stub walk-forward to return a median that's clearly NOT the proxy 1.5×0.5=0.75.
    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_walk_forward",
        lambda path, config, n_folds=5: {
            "folds": [{"start": "2024-01", "end": "2024-06", "sharpe": 0.42, "trades_count": 12}] * 5,
            "median_sharpe": 0.42, "min_sharpe": 0.42, "mean_sharpe": 0.42,
            "n_folds": 5, "windows_with_zero_trades": 0,
        },
    )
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
    # walk_forward_sharpe MUST be 0.42 (the real walk-forward median),
    # NOT 0.75 (the dead oos × 0.5 proxy).
    assert abs(wf - 0.42) < 0.001, (
        f"walk_forward_sharpe should be the REAL walk-forward median 0.42, got {wf}. "
        f"If you see 0.75 ( = 1.5 × 0.5 ), the dead oos×0.5 proxy resurfaced."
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
    # Isolation from ambient flint state (item #21a): not testing the
    # freshness gate — force it to fall open regardless of :8000's state.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

    from datetime import datetime, timezone, timedelta
    old_end = (datetime.now(tz=timezone.utc) - timedelta(days=180)).strftime("%Y-%m-%d")
    signal = {
        "researcher_id": "researcher_skip_test", "asset_class": "crypto_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1,
                      "venues": ["hyperliquid"], "liquidity_filter": "24h volume > $50M"},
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
    accepted, sig_id, _ = submit_signal(signal, strategy_py_content=_TEST_STRATEGY_PY_CODE)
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
    # Isolation from ambient flint state (item #21a): not testing the
    # freshness gate — force it to fall open regardless of :8000's state.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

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
    # Phase A-4 (2026-04-21): post-template-deletion, there is no fallback path
    # for real_run_tech to call instead of direct-code. The original A-2 test
    # blew up on generate_strategy_code; that function no longer exists, so
    # the contract holds by construction. We still verify the filed file
    # contains the researcher's marker class.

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
                      "instrument_count_estimate": 1, "venues": ["hyperliquid"], "liquidity_filter": "n/a"},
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
    # Force the direct-DB read path for this test's tmp_path flint.duckdb.
    # Scheduler defaults to HTTP (see _real_tick_paper_trading); without this,
    # the real tick silently queries whatever flint serve happens to be live
    # on :8000 in the dev environment instead of the isolated tmp_path store
    # seeded below, so it finds no "real_sess_99" session and inserts nothing.
    monkeypatch.setenv("FLINT_API_BASE", "")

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


def test_no_caveman_compression_after_phase_a3(_tmp_path: Path | None = None) -> None:
    """Phase A-3 (2026-04-21) merged qsd+qt into reviewer_flint, whose job now
    includes RE-RUNNING the researcher's strategy.py and writing reasoning that
    cites specific numbers (claimed vs reproduced Sharpe, variant count diff,
    fee-adjusted return, etc). That reasoning needs structure, not terseness.
    Caveman was a Phase 3 token-economy hack; direct-code submissions are
    substance-heavy enough that compression hurts more than it saves.

    Invariant: no 'Terse like caveman' in the scheduler prompts post-A-3.
    Earlier test (test_caveman_activation_on_qsd_only) required exactly one;
    superseded here.
    """
    from pathlib import Path as _P
    src = _P("orchestrator/scheduler.py").read_text()
    assert src.count("Terse like caveman") == 0, (
        f"caveman compression resurfaced in scheduler.py ({src.count('Terse like caveman')} hits). "
        f"Researchers and reviewers both need space for full reasoning post-A-3."
    )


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


def test_tick_dispatches_one_researcher_when_throttle_clear(tmp_path: Path, monkeypatch) -> None:
    """2026-04-25 throttle: tick() dispatches exactly MAX_PARALLEL_RESEARCHERS
    (= 1) researcher per tick, AND only when the hourly throttle is clear
    (no researcher session started within RESEARCHER_MIN_SECONDS_BETWEEN_DISPATCHES).

    Replaces the prior 3-parallel test (the 3-parallel design from 2026-04-22
    was reverted to 1/hr to keep weekly Max-plan quota under control while
    the scheduler runs unattended). See firm/strategy_config.yaml#/research.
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

    # Need >= 3 active researchers + 1 qsd (so the dispatch silent-skip
    # warning doesn't fire and pollute the test).
    now_iso = datetime.utcnow().isoformat() + "Z"
    conn = sqlite3.connect(ledger_path)
    for name in ("alice", "bob", "carol", "dave"):
        conn.execute(
            "INSERT INTO agents (agent_id, role, created_at, active) "
            "VALUES (?, 'researcher', ?, 1)",
            (f"researcher_{name}", now_iso),
        )
    conn.execute(
        "INSERT INTO agents (agent_id, role, created_at, active) "
        "VALUES ('qsd_main', 'qsd', ?, 1)", (now_iso,)
    )
    conn.commit()
    conn.close()

    # Stub the parallel dispatcher so we don't actually spawn claude.
    # Returns a fake Popen-like object that immediately yields a
    # zero-exit minimal JSON output.
    import json as _json
    fake_stdout = _json.dumps({
        "type": "result", "subtype": "success",
        "result": "stubbed researcher run",
        "is_error": False,
        "usage": {"input_tokens": 100, "output_tokens": 100,
                  "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
    })

    class _FakeProc:
        pid = 99999
        returncode = 0
        def communicate(self, timeout=None):
            return (fake_stdout, "")
        def kill(self): pass
        def wait(self): pass

    spawn_calls = []
    def _stub_spawn(prompt, allowed_tools, max_turns=30, cwd=None):
        spawn_calls.append({"prompt_head": prompt[:60], "tools": allowed_tools})
        return _FakeProc()
    monkeypatch.setattr("orchestrator.scheduler._spawn_claude_headless", _stub_spawn)

    # Force the QSD dispatch to also stub-out (it uses run_claude_headless,
    # not _spawn_claude_headless). Empty stdout = parsed tokens = 0.
    monkeypatch.setattr(
        "orchestrator.scheduler.run_claude_headless",
        lambda *args, **kwargs: (0, _json.dumps({"type": "result", "is_error": False,
                                                  "usage": {"input_tokens": 50, "output_tokens": 50,
                                                            "cache_creation_input_tokens": 0,
                                                            "cache_read_input_tokens": 0}})),
    )

    from orchestrator.scheduler import tick
    tick(mock=False)

    # Assertion: exactly 1 spawn_claude_headless call (throttle-gated single dispatch)
    assert len(spawn_calls) == 1, (
        f"expected 1 researcher spawn per tick (MAX_PARALLEL_RESEARCHERS=1); "
        f"got {len(spawn_calls)}. Check scheduler.py researcher dispatch loop."
    )

    # 1 session logged in ledger
    conn = sqlite3.connect(ledger_path)
    rows = conn.execute(
        "SELECT COUNT(*) FROM sessions WHERE role='researcher'"
    ).fetchone()
    conn.close()
    assert rows[0] == 1, f"expected 1 researcher session in ledger, got {rows[0]}"

    # Second tick within the same minute should be throttle-gated to 0 dispatches
    # (the first tick just started a session ~now, well under the 60-min gate).
    spawn_calls.clear()
    from orchestrator.scheduler import tick as tick2
    tick2(mock=False)
    assert len(spawn_calls) == 0, (
        f"expected throttle to gate the second tick (no dispatch within 60m of "
        f"the first); got {len(spawn_calls)} spawns."
    )


def test_tick_dispatch_survives_ambient_real_firm_halt(tmp_path: Path, monkeypatch) -> None:
    """Board #27: test_tick_dispatches_one_researcher_when_throttle_clear
    failed whenever the checkout's REAL firm/HALT existed (it is deliberately
    parked right now on the operator's checkout as a safety measure). The
    test patches scheduler.FIRM_ROOT + orchestrator.FIRM_ROOT, and tick()'s
    own top-of-tick HALT check resolves those at call time — but
    tick(mock=False) also consults spend_breaker.should_block_dispatch(),
    whose HALT path was a module-level constant bound at import time to the
    checkout's production firm/HALT (the June-2026 ledger-wipe class:
    def-time path binding routing reads/writes to prod). With the real HALT
    present, every real-mode dispatch was refused and the test saw 0 spawns.

    Reproduction: ensure the checkout's real firm/HALT exists, then re-run
    the dispatch test — it must pass regardless of ambient HALT state.

    SAFETY: if firm/HALT already exists (parked by the operator) this test
    does NOT create or delete anything — it must never remove a HALT it did
    not create."""
    import orchestrator.scheduler as sched
    import pytest

    real_firm = Path(sched.__file__).resolve().parent.parent / "firm"
    real_halt = real_firm / "HALT"
    created = False
    if not real_halt.exists():
        real_firm.mkdir(parents=True, exist_ok=True)
        real_halt.touch()
        created = True
    try:
        sub = tmp_path / "under_ambient_halt"
        sub.mkdir()
        with pytest.MonkeyPatch.context() as mp:
            test_tick_dispatches_one_researcher_when_throttle_clear(sub, mp)
    finally:
        # Restore ONLY what we created; never remove a pre-existing HALT.
        if created and real_halt.exists():
            real_halt.unlink()


def test_tick_refuses_when_halt_in_patched_firm_root(tmp_path: Path, monkeypatch) -> None:
    """Board #27 complement: HALT in the TEMP (patched) firm root must still
    fire the refusal — both at tick()'s top-of-tick check and at the
    spend-breaker level (should_block_dispatch must resolve the patched
    firm root at call time, not the import-time production path)."""
    import importlib

    ledger_path = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    firm_root.mkdir()
    (firm_root / "HALT").touch()

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", ledger_path)
    monkeypatch.setattr("orchestrator.scheduler.FIRM_ROOT", firm_root)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger
    init_ledger(ledger_path)

    from orchestrator.scheduler import tick
    result = tick(mock=False)
    assert result.get("halted") is True, (
        f"tick() must refuse when HALT exists in the patched firm root; got {result}"
    )

    from orchestrator import spend_breaker
    assert spend_breaker.should_block_dispatch() is True, (
        "should_block_dispatch() must see the HALT in the patched "
        "orchestrator.FIRM_ROOT (call-time resolution), not consult the "
        "import-time production path"
    )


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
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1, "venues": ["hyperliquid"]},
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


from orchestrator.flint_bridge import run_backtest, start_paper
from unittest.mock import patch


def test_start_paper_posts_correct_body(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = _write_test_strategy_py(tmp_path)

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
    # Code must travel inside the request unmodified — flint serve compiles it.
    # Phase A-4: tests use _write_test_strategy_py which writes a TestStrategy
    # class. (Pre-A-4 the bridge emitted GeneratedZScoreStrategy via templates.)
    assert "TestStrategy" in body["code"]
    # Kill switch wired into risk_config
    assert body["risk_config"]["max_drawdown_pct"] == 0.10
    assert body["risk_config"]["max_position_pct"] == 0.95


def test_start_paper_raises_on_http_error(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = _write_test_strategy_py(tmp_path)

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
    strat_path = _write_test_strategy_py(tmp_path)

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


def test_poll_paper_fills_includes_replay_trades(tmp_path: Path) -> None:
    """Flint v1.5.x routes ALL paper trades through replay-forward execution
    (PaperTradingEngine.deploy_session). Every trade arrives with
    is_replay=True. Filtering them out (the v1.4 behavior) made
    poll_paper_fills return [] for every paper session and broke
    paper-PnL sync end-to-end. Accept replay trades as real paper fills.

    Bug-loop regression: an empty paper_fills table on a session whose
    Flint API reports total_trades>=1 was a load-bearing silent failure
    that prevented every strategy from ever promoting past paper_trading.
    """
    db = tmp_path / "flint.duckdb"
    sid = "sess0003"
    _seed_paper_trades(db, sid, [
        {"trade_id": "replay-0", "market": "SOL-PERP", "side": "long",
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
    assert len(fills) == 2, f"v1.5.x replay trades must be accepted as paper fills; got {len(fills)}"
    pnls = sorted(f["pnl_contribution_usd"] for f in fills)
    assert pnls == [10.0, 50.0]


def test_poll_paper_fills_uses_http_when_api_base_set(tmp_path: Path) -> None:
    """Bug-loop regression: when `flint serve` holds the DuckDB exclusive lock,
    opening flint.duckdb from the scheduler process throws

        IO Error: Could not set lock on file "...flint.duckdb":
        Conflicting lock is held in ... (PID NNNN)

    so every paper fill poll fails and no strategy ever ingests trades.
    Fix: when an `api_base` is supplied, poll_paper_fills must call Flint's
    HTTP API (`GET /api/v1/paper/trades/{session_id}`) instead of opening
    DuckDB directly. This test pins that behavior by passing a non-existent
    store_path — if the implementation still touches DuckDB the test errors.
    """
    from unittest import mock

    nonexistent_db = tmp_path / "definitely_not_here.duckdb"
    sid = "live-sess-001"
    fake_trades = [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 1.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000,
         "pnl": 5.0, "fees": 0.0, "is_replay": True},
        {"trade_id": "t2", "market": "SOL-PERP", "side": "short",
         "size": 2.0, "entry_price": 110.0, "exit_price": 108.0,
         "entry_ts": 1_700_002_000, "exit_ts": 1_700_003_000,
         "pnl": 4.0, "fees": 0.0, "is_replay": False},
    ]

    with mock.patch(
        "orchestrator.flint_bridge._http_get_json",
        return_value={"trades": fake_trades},
    ) as m:
        fills = poll_paper_fills(
            sid,
            datetime.fromtimestamp(0, tz=timezone.utc),
            api_base="http://127.0.0.1:8000",
            store_path=str(nonexistent_db),
        )

    m.assert_called_once_with("http://127.0.0.1:8000/api/v1/paper/trades/live-sess-001")
    assert not nonexistent_db.exists(), "HTTP path must not touch DuckDB"
    assert len(fills) == 2
    pnls = sorted(f["pnl_contribution_usd"] for f in fills)
    assert pnls == [4.0, 5.0]
    f = fills[0]
    assert set(f.keys()) == {"instrument", "side", "size", "fill_price", "filled_at", "pnl_contribution_usd"}


def test_poll_paper_fills_http_filters_by_since(tmp_path: Path) -> None:
    """HTTP path must apply the same `since` filter as the DB path: only
    trades whose exit_ts is strictly greater than `since` are returned.
    """
    from unittest import mock

    fake_trades = [
        {"trade_id": "t1", "market": "SOL-PERP", "side": "long",
         "size": 1.0, "entry_price": 100.0, "exit_price": 105.0,
         "entry_ts": 1_700_000_000, "exit_ts": 1_700_001_000,
         "pnl": 5.0, "fees": 0.0, "is_replay": False},
        {"trade_id": "t2", "market": "SOL-PERP", "side": "short",
         "size": 2.0, "entry_price": 110.0, "exit_price": 108.0,
         "entry_ts": 1_700_002_000, "exit_ts": 1_700_003_000,
         "pnl": 4.0, "fees": 0.0, "is_replay": False},
    ]
    since = datetime.fromtimestamp(1_700_001_000, tz=timezone.utc)
    with mock.patch(
        "orchestrator.flint_bridge._http_get_json",
        return_value={"trades": fake_trades},
    ):
        fills = poll_paper_fills(
            "sid", since, api_base="http://127.0.0.1:8000",
            store_path=str(tmp_path / "x.duckdb"),
        )
    assert len(fills) == 1
    assert fills[0]["pnl_contribution_usd"] == 4.0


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
    strat_path = _write_test_strategy_py(tmp_path)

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
    # Isolation from ambient flint state (item #21a): not testing the
    # freshness gate — force it to fall open regardless of :8000's state.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

    # Submit a well-formed solana_perps z-score signal that QSD-mock would approve
    signal = {
        "researcher_id": "researcher_test",
        "asset_class": "solana_perps",
        "universe": {"specification": "SOL-PERP on Hyperliquid", "instrument_count_estimate": 1,
                      "venues": ["hyperliquid"], "liquidity_filter": "24h volume > $50M"},
        "economic_hypothesis": {
            "claim": "Drift perp funding rates above the 95th percentile of their 30-day distribution predict 8-hour mean-reversion of the mark price, because overleveraged longs are being forced to pay shorts at unsustainable rates.",
            "mechanism": "When perp funding spikes, longs are overextended relative to spot. Market makers providing liquidity to longs accumulate short inventory and require compensation. Spikes resolve via retail capitulation or position-uneconomic-unwinds within 4-12 hours.",
            "why_persists": "Retail on Hyperliquid is sticky and arb capacity is bounded by orderbook depth (~$5M/side). Capacity constraint not information gap.",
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
    accepted, sig_id, _ = submit_signal(signal, strategy_py_content=_TEST_STRATEGY_PY_CODE)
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
    # Force the direct-DB read path for this test (no `flint serve` running).
    # Scheduler defaults to HTTP; empty FLINT_API_BASE flips it back to DB.
    monkeypatch.setenv("FLINT_API_BASE", "")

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


def test_run_backtest_friendly_error_on_list_universe(tmp_path: Path) -> None:
    """A list passed as `universe` should raise ValueError, not TypeError from regex."""
    art = _toy_zscore_artifact()
    strat_path = _write_test_strategy_py(tmp_path)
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
    strat_path = _write_test_strategy_py(tmp_path)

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
    strat_path = _write_test_strategy_py(tmp_path)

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
        strat_path = _write_test_strategy_py(tmp_path)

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


def test_run_walk_forward_returns_per_fold_metrics(tmp_path: Path) -> None:
    """Phase A polish (2026-04-22): replace the oos_sharpe × 0.5 walk-forward
    PROXY (RUNBOOK §9.7) with REAL walk-forward — divide the full data
    range into N equal-time slices, run backtest on each, report per-fold
    Sharpe + median + min. Auto-promoter then gates on the median across
    folds, not a single noisy 3-month window.

    Invariants:
      1. Returns a dict with keys: folds (list of {start, end, sharpe,
         trades_count}), median_sharpe, min_sharpe, mean_sharpe, n_folds.
      2. Default n_folds = 5.
      3. Each fold uses the same fee/slippage/rf model as run_backtest.
      4. Total wall-clock ~= n_folds × single backtest (no parallelism
         needed — single Tech session is fine).
    """
    from flint.store import FlintStore
    from orchestrator.flint_bridge import run_walk_forward
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    # 800 hourly bars = 33 days; 5 folds × ~6 days each. Just enough for
    # the strategy to fire some trades in each fold.
    store.upsert_candles(_make_synthetic_candles(n=800))
    store.close()

    strat_path = _write_test_strategy_py(tmp_path)
    result = run_walk_forward(
        strat_path,
        {
            "start_date": "2023-11-14",
            "end_date":   "2023-12-17",
            "initial_capital": 10_000.0,
            "universe": "SOL-PERP",
            "store_path": str(db),
            "raw_output_dir": str(tmp_path / "wf"),
        },
        n_folds=5,
    )

    assert "folds" in result
    assert isinstance(result["folds"], list)
    assert len(result["folds"]) == 5, f"expected 5 folds, got {len(result['folds'])}"
    for f in result["folds"]:
        assert "start" in f and "end" in f
        assert "sharpe" in f
        assert "trades_count" in f
    # Aggregate metrics
    assert "median_sharpe" in result
    assert "min_sharpe" in result
    assert "mean_sharpe" in result
    assert "n_folds" in result
    assert result["n_folds"] == 5
    # Sanity: median and min should be finite numbers (or None for zero-trade folds)
    assert result["median_sharpe"] is not None
    assert result["min_sharpe"] is not None


def test_real_run_tech_uses_walk_forward_for_promotion(tmp_path: Path, monkeypatch) -> None:
    """real_run_tech now stores the REAL walk-forward median in
    strategies.walk_forward_sharpe (replacing the oos × 0.5 proxy). Test:
    stub bridge.run_walk_forward to return a known median, verify the
    persisted row matches."""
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
    from orchestrator import register_agent
    register_agent("researcher_wf", role="researcher", daily_signal_quota=10)
    # Isolation from ambient flint state (item #21a): not testing the
    # freshness gate — force it to fall open regardless of :8000's state.
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness", lambda *a, **kw: None)

    sig_id = "sig_wf_test_0001"
    sig_dir = firm_root / "signals" / sig_id
    sig_dir.mkdir(parents=True, exist_ok=True)
    strategy_py_path = sig_dir / "strategy.py"
    strategy_py_path.write_text(_TEST_STRATEGY_PY_CODE)
    signal_json_path = sig_dir / "signal.json"
    signal_json_path.write_text(_json_dumps_minimal_signal(sig_id, "researcher_wf"))

    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status, strategy_py_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sig_id, "researcher_wf", "2026-04-22T00:00:00Z", "crypto_perps",
         str(signal_json_path), "approved", str(strategy_py_path)),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_backtest",
        lambda path, config: {
            "oos_sharpe": 0.6, "oos_sharpe_gross": 0.85, "risk_free_rate_annual": 0.05,
            "walk_forward_sharpe": None,
            "max_drawdown_pct": -5.0, "turnover_annualized": 30.0,
            "total_return_pct": 5.0, "trades_count": 25,
            "correlation_to_live_book": None,
            "oos_period": {"start": "2023-11-01", "end": "2026-04-22"},
            "transaction_costs_bps": 5.0, "slippage_model": "FillPipeline",
            "raw_flint_output_path": str(path) + ".raw",
        },
    )
    # Walk-forward returns a clearly-distinct median (0.42) so we can verify
    # it's the value persisted, not the run_backtest 0.6.
    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_walk_forward",
        lambda path, config, n_folds=5: {
            "folds": [
                {"start": "2024-01", "end": "2024-06", "sharpe": 0.30, "trades_count": 10},
                {"start": "2024-06", "end": "2024-12", "sharpe": 0.55, "trades_count": 12},
                {"start": "2024-12", "end": "2025-06", "sharpe": 0.42, "trades_count": 14},
                {"start": "2025-06", "end": "2025-12", "sharpe": 0.71, "trades_count": 11},
                {"start": "2025-12", "end": "2026-04", "sharpe": -0.10, "trades_count": 8},
            ],
            "median_sharpe": 0.42,
            "min_sharpe": -0.10,
            "mean_sharpe": 0.376,
            "n_folds": 5,
        },
    )

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(
        store_path=str(tmp_path / "unused.duckdb"),
        bt_window_override=("2025-10-01", "2026-04-15"),
    )
    assert len(result["produced"]) == 1
    strat_id = result["produced"][0]

    conn = sqlite3.connect(ledger_path)
    row = conn.execute(
        "SELECT oos_sharpe, walk_forward_sharpe FROM strategies WHERE strategy_id=?",
        (strat_id,),
    ).fetchone()
    conn.close()
    assert abs(row[0] - 0.6) < 1e-9, f"oos_sharpe should be the bridge's 0.6, got {row[0]}"
    assert abs(row[1] - 0.42) < 1e-9, (
        f"walk_forward_sharpe should be the REAL median 0.42 (not the proxy 0.30 = oos*0.5), got {row[1]}"
    )


def _seed_marginal_band_signal(tmp_path: Path, monkeypatch, sig_id: str,
                               researcher_id: str, oos_sharpe: float) -> None:
    """Shared setup for the optimize-step tests (board #26): temp ledger +
    one approved direct-code signal, run_backtest stubbed to return
    `oos_sharpe` (pick a value inside the marginal band [0.6, 1.0] to drive
    the optimize path), run_walk_forward stubbed, freshness gate open."""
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
    from orchestrator import register_agent
    register_agent(researcher_id, role="researcher", daily_signal_quota=10)
    monkeypatch.setattr("orchestrator.scheduler.fetch_data_freshness",
                        lambda *a, **kw: None)

    sig_dir = firm_root / "signals" / sig_id
    sig_dir.mkdir(parents=True, exist_ok=True)
    strategy_py_path = sig_dir / "strategy.py"
    strategy_py_path.write_text(_TEST_STRATEGY_PY_CODE)
    signal_json_path = sig_dir / "signal.json"
    signal_json_path.write_text(_json_dumps_minimal_signal(sig_id, researcher_id))

    conn = sqlite3.connect(ledger_path)
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status, strategy_py_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (sig_id, researcher_id, "2026-07-02T00:00:00Z", "crypto_perps",
         str(signal_json_path), "approved", str(strategy_py_path)),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_backtest",
        lambda path, config: {
            "oos_sharpe": oos_sharpe, "walk_forward_sharpe": None,
            "max_drawdown_pct": -4.0, "turnover_annualized": 30.0,
            "total_return_pct": 5.0, "trades_count": 20,
            "correlation_to_live_book": None,
            "oos_period": {"start": "2025-10-01", "end": "2026-04-15"},
            "transaction_costs_bps": 5.0, "slippage_model": "FillPipeline",
            "raw_flint_output_path": str(path) + ".raw",
        },
    )
    monkeypatch.setattr(
        "orchestrator.flint_bridge.run_walk_forward",
        lambda path, config, n_folds=5: {
            "folds": [{"start": "2024-01", "end": "2024-06",
                       "sharpe": 0.5, "trades_count": 12}] * 3,
            "median_sharpe": 0.5, "min_sharpe": 0.5, "mean_sharpe": 0.5,
            "n_folds": 3, "windows_with_zero_trades": 0,
        },
    )


def test_real_run_tech_optimize_step_actually_runs(tmp_path: Path, monkeypatch) -> None:
    """Board #26 bug: the optimize-marginal step in real_run_tech referenced
    `_fb` — an alias imported only inside _resolve_paper_config, never in
    real_run_tech's scope — so EVERY optimize attempt died on
    `NameError: name '_fb' is not defined`, swallowed by the step's broad
    `except Exception` and logged as "optimize step skipped". The Optuna
    marginal-Sharpe optimization had likely never executed in production.

    Invariant restored: a backtest whose oos_sharpe lands in the marginal
    band [0.6, 1.0] must actually invoke optimize_marginal_strategy with the
    signal's market and the backtest Sharpe."""
    sig_id = "sig_opt_runs_01"
    _seed_marginal_band_signal(tmp_path, monkeypatch, sig_id,
                               "researcher_opt_runs", oos_sharpe=0.7)

    opt_calls: list[dict] = []

    def _spy_optimize(code, market, current_sharpe, **kwargs):
        opt_calls.append({"code": code, "market": market,
                          "current_sharpe": current_sharpe})
        return None  # "no improvement found" — the quiet path

    monkeypatch.setattr("orchestrator.scheduler.optimize_marginal_strategy",
                        _spy_optimize)

    from orchestrator.scheduler import real_run_tech
    result = real_run_tech(
        store_path=str(tmp_path / "unused.duckdb"),
        bt_window_override=("2025-10-01", "2026-04-15"),
    )
    assert len(result["produced"]) == 1, f"produce failed: {result}"

    assert len(opt_calls) == 1, (
        "optimize_marginal_strategy must be invoked for an in-band "
        f"(0.6 <= 0.7 <= 1.0) backtest; got {len(opt_calls)} calls. "
        "If 0, the optimize step died before reaching it (the _fb NameError "
        "class of bug)."
    )
    assert opt_calls[0]["market"] == "SOL-PERP"
    assert abs(opt_calls[0]["current_sharpe"] - 0.7) < 1e-9


def test_real_run_tech_optimize_programming_error_is_loud(tmp_path: Path, monkeypatch, capsys) -> None:
    """Board #26, part 2: the optimize step's `except Exception` swallowed
    programming errors (the _fb NameError hid for weeks as a one-line
    "optimize step skipped" info log). Programming errors must now be LOUD:
    ERROR-logged with the full traceback and counted in
    scheduler.OPTIMIZE_STEP_ERRORS — while still not failing the signal
    (the optimize step is advisory; strategy production must survive it)."""
    import orchestrator.scheduler as sched

    sig_id = "sig_opt_err_01"
    _seed_marginal_band_signal(tmp_path, monkeypatch, sig_id,
                               "researcher_opt_err", oos_sharpe=0.7)

    def _broken_optimize(code, market, current_sharpe, **kwargs):
        raise AttributeError("simulated programming defect in optimize step")

    monkeypatch.setattr("orchestrator.scheduler.optimize_marginal_strategy",
                        _broken_optimize)

    errors_before = sched.OPTIMIZE_STEP_ERRORS
    result = sched.real_run_tech(
        store_path=str(tmp_path / "unused.duckdb"),
        bt_window_override=("2025-10-01", "2026-04-15"),
    )

    # Advisory step: the signal must still produce a strategy.
    assert len(result["produced"]) == 1, f"produce failed: {result}"
    # Loud: counter incremented + traceback in the ERROR log.
    assert sched.OPTIMIZE_STEP_ERRORS == errors_before + 1, (
        "programming errors in the optimize step must increment "
        "scheduler.OPTIMIZE_STEP_ERRORS"
    )
    out = capsys.readouterr().out
    assert "ERROR" in out
    assert "Traceback" in out, (
        "programming errors in the optimize step must be logged with the "
        "full traceback, not a one-line 'skipped' message"
    )
    assert "simulated programming defect" in out


def test_real_run_tech_tests_survive_stale_ambient_flint_server(tmp_path: Path) -> None:
    """Regression guard for ambient-host coupling (predecessor stash-bisect +
    lead, item #21a): `real_run_tech`'s freshness gate calls
    `fetch_data_freshness(flint_api_base=...)` which — pre-fix — always hit
    the hardcoded 'http://127.0.0.1:8000' with no test-side isolation. If a
    real (or fake) server happened to be listening on :8000 and reported
    stale market data, every `test_real_run_tech_*` test below would fail
    (signals get skipped by the freshness gate) — nondeterministically,
    depending on what else is running on the dev box.

    This test starts a throwaway HTTP server on 127.0.0.1:8000 that always
    reports maximally-stale freshness data for every known market, then
    re-invokes each of the 8 `test_real_run_tech_*` test functions under it.
    They must all still pass — each is responsible for isolating itself
    from ambient flint state (by monkeypatching `fetch_data_freshness`
    directly, since none of them are testing the freshness gate itself).
    """
    import http.server
    import json as _j
    import threading

    import pytest

    class _StaleFreshnessHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (stdlib handler API)
            if self.path == "/api/v1/data/freshness":
                payload = _j.dumps({
                    "freshness": [
                        {"market": m, "data_type": dt, "age_s": 10**9}
                        for m in ("BTC-PERP", "ETH-PERP", "SOL-PERP")
                        for dt in ("candles", "funding_rates")
                    ]
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *args, **kwargs) -> None:  # silence stdout spam
            pass

    server = http.server.HTTPServer(("127.0.0.1", 8000), _StaleFreshnessHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        target_tests = [
            test_real_run_tech_uses_venue_from_signal_universe,
            test_real_run_tech_defaults_venue_to_hyperliquid_when_absent,
            test_real_run_tech_persists_strategy_name,
            test_real_run_tech_walk_forward_no_longer_uses_proxy,
            test_real_run_tech_skips_paper_below_promotion_threshold,
            test_real_run_tech_uses_direct_code_when_present,
            test_real_run_tech_processes_one_signal,
            test_real_run_tech_uses_walk_forward_for_promotion,
        ]
        for i, fn in enumerate(target_tests):
            sub_tmp = tmp_path / f"sub{i}_{fn.__name__}"
            sub_tmp.mkdir()
            with pytest.MonkeyPatch.context() as mp:
                fn(sub_tmp, mp)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_run_backtest_subtracts_risk_free_rate(tmp_path: Path) -> None:
    """Phase A bug-loop (2026-04-22): Flint computes Sharpe with rf=0
    (Information Ratio convention), which inflates the headline number for
    any strategy that's net-long-exposed during a positive-rate environment.
    Bridge must apply rf adjustment so 'oos_sharpe' is a true Sharpe.

    Invariants:
      1. Default config: rf = 5% annual (3-month US T-bill convention).
      2. Returned 'oos_sharpe' is rf-adjusted: oos_sharpe = IR - rf/vol.
      3. Raw IR (rf=0) is preserved in 'oos_sharpe_gross' so reviewer can
         audit the adjustment if ever needed.
      4. Setting rf=0 in config restores the IR-only behavior (escape hatch).

    Math: Sharpe = (R_p - R_f) / σ_p. Flint returns IR = R_p / σ_p.
    Adjustment: Sharpe = IR - R_f / σ_p. Done as a post-hoc subtraction
    using the annualized-vol Flint already computes.
    """
    from flint.store import FlintStore
    db = tmp_path / "flint.duckdb"
    store = FlintStore(str(db))
    store.upsert_candles(_make_synthetic_candles(n=400))
    store.close()

    strat_path = _write_test_strategy_py(tmp_path)
    common_config = {
        "start_date": "2023-11-14", "end_date": "2023-11-30",
        "initial_capital": 10_000.0, "universe": "SOL-PERP",
        "store_path": str(db),
    }

    res_ir = run_backtest(strat_path, {**common_config, "risk_free_rate_annual": 0.0,
                                         "raw_output_dir": str(tmp_path / "rf0")})
    res_rf = run_backtest(strat_path, {**common_config, "risk_free_rate_annual": 0.05,
                                         "raw_output_dir": str(tmp_path / "rf5")})

    # oos_sharpe_gross is the raw Flint IR, identical regardless of rf
    assert "oos_sharpe_gross" in res_ir
    assert "oos_sharpe_gross" in res_rf
    assert abs(res_ir["oos_sharpe_gross"] - res_rf["oos_sharpe_gross"]) < 1e-9

    # rf=0 → no shift
    assert abs(res_ir["oos_sharpe"] - res_ir["oos_sharpe_gross"]) < 1e-9

    # rf=5% → strictly lower headline (when vol > 0)
    if abs(res_rf["oos_sharpe_gross"]) > 1e-9 or res_rf.get("trades_count", 0) > 0:
        assert res_rf["oos_sharpe"] < res_rf["oos_sharpe_gross"], (
            f"rf-adjusted oos_sharpe ({res_rf['oos_sharpe']:.4f}) must be strictly "
            f"less than oos_sharpe_gross ({res_rf['oos_sharpe_gross']:.4f}) when rf>0"
        )

    # Default behavior (no key): rf must default to 0.05.
    res_default = run_backtest(strat_path, {**common_config,
                                              "raw_output_dir": str(tmp_path / "rfdef")})
    assert abs(res_default["oos_sharpe"] - res_rf["oos_sharpe"]) < 1e-9, (
        "Default rf must be 0.05 — changing here breaks all calibrated promotion "
        "thresholds. If you change it, update RUNBOOK + this test deliberately."
    )


def test_run_backtest_friendly_error_on_bad_capital(tmp_path: Path) -> None:
    art = _toy_zscore_artifact()
    strat_path = _write_test_strategy_py(tmp_path)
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
    strat_path = _write_test_strategy_py(tmp_path)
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
    """Manual runner for `python tests/test_flint_bridge.py`.

    Tests to run are discovered via a globals() scan for test_* callables —
    NOT a hand-typed list — so a typo/rename can never again silently
    reference a nonexistent test and crash the whole runner with a
    NameError (2026-xx-xx: this list once called
    `test_poll_paper_fills_excludes_replay_trades`, which had been renamed
    to `test_poll_paper_fills_includes_replay_trades`; `python
    tests/test_flint_bridge.py` — mandatory bug-loop step 3 per CLAUDE.md —
    crashed before running a single test).

    A test is manually runnable if its only parameter is `tmp_path` (a real
    filesystem tmpdir we hand it) or `_tmp_path` (unused/optional), or it
    takes no parameters. Anything else (`monkeypatch`, `capsys`, ...) needs a
    real pytest fixture and is only runnable under pytest — those are
    SKIP-printed instead of silently dropped.
    """
    import inspect
    import tempfile

    tests = sorted(
        (name, fn) for name, fn in globals().items()
        if name.startswith("test_") and inspect.isfunction(fn)
    )

    with tempfile.TemporaryDirectory() as td:
        tp = Path(td)
        for name, fn in tests:
            params = list(inspect.signature(fn).parameters)
            if params and params[0] not in ("tmp_path", "_tmp_path"):
                print(f"SKIP  {name} (pytest-only; run `pytest tests/`)")
                continue
            if len(params) > 1:
                print(f"SKIP  {name} (pytest-only; run `pytest tests/`)")
                continue
            if params:
                sub = tp / name
                sub.mkdir()
                fn(sub)
            else:
                fn()
            print(f"PASS  {name}")


if __name__ == "__main__":
    _run_all()
