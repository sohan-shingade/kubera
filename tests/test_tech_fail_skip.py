"""real_run_tech must auto-reject signals that have failed 3+ times.

Background: sig_978d7e015c24 has been failing every tick for hours
because the bridge falls back to a Python engine that exceeds the 300s
timeout. Tech retries it on every tick, blocking the actual queue.

Fix: track failures per signal in signals.tech_fail_count. After
3 failures, reject the signal as 'tech_unprocessable' so it leaves
the approved queue. Researcher must resubmit if they want another try.
"""
from __future__ import annotations

from pathlib import Path


def test_tech_fail_count_column_exists(tmp_path: Path) -> None:
    """Migration must add tech_fail_count INTEGER DEFAULT 0 to signals."""
    from orchestrator.ledger import init_ledger
    import sqlite3
    db = tmp_path / "ledger.db"
    init_ledger(db)
    cols = {row[1] for row in sqlite3.connect(db).execute("PRAGMA table_info(signals)")}
    assert "tech_fail_count" in cols, f"missing column; got {cols}"


def test_real_run_tech_increments_fail_count_and_rejects_at_threshold(
    tmp_path: Path, monkeypatch
) -> None:
    """3 consecutive bridge errors → signal moves approved → rejected
    with category=tech_unprocessable. Stops infinite retry loop.

    Setup: seed an approved signal, force flint_bridge.run_backtest to raise,
    invoke real_run_tech 3 times, observe state transitions.
    """
    import importlib
    import sqlite3

    db = tmp_path / "ledger.db"
    firm_root = tmp_path / "firm"
    (firm_root / "signals" / "sig_failtest1234").mkdir(parents=True)

    ledger_mod = importlib.import_module("orchestrator.ledger")
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db)
    import orchestrator
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", firm_root)
    import orchestrator.scheduler as SCH
    monkeypatch.setattr(SCH, "FIRM_ROOT", firm_root)

    from orchestrator.ledger import init_ledger, ledger
    init_ledger(db)

    # Seed a researcher + approved signal directly
    artifact_path = firm_root / "signals" / "sig_failtest1234" / "signal.json"
    artifact_path.write_text('{"signal_id": "sig_failtest1234", "asset_class": "crypto_perps"}')
    strat_py_path = firm_root / "signals" / "sig_failtest1234" / "strategy.py"
    strat_py_path.write_text(
        "from flint.strategy.base import Strategy\n"
        "class FailTestStrat(Strategy):\n"
        "    @property\n"
        "    def name(self): return 'FailTestStrat'\n"
        "    def reset(self): pass\n"
        "    def on_candle(self, c, h, ctx=None): return None\n"
    )

    with ledger() as conn:
        conn.execute(
            "INSERT INTO agents (agent_id, role, created_at) VALUES (?,?,?)",
            ("researcher_failtest", "researcher", "2026-04-28T00:00:00Z"),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
            "artifact_path, status, tokens_used, strategy_py_path) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                "sig_failtest1234",
                "researcher_failtest",
                "2026-04-28T00:00:00Z",
                "crypto_perps",
                str(artifact_path),
                "approved",
                0,
                str(strat_py_path),
            ),
        )

    # Force the bridge to raise — real-world parallel: Rust adapter missing
    # get_funding_rates → Python fallback → 300s timeout
    from orchestrator import flint_bridge

    def boom(*args, **kwargs):
        raise RuntimeError("Backtest exceeded 300s time limit")

    monkeypatch.setattr(flint_bridge, "run_backtest", boom)

    # Tick 1: fail count 0→1, signal still approved
    SCH.real_run_tech(max_signals_per_tick=5)
    with ledger() as conn:
        row = conn.execute(
            "SELECT status, tech_fail_count FROM signals WHERE signal_id=?",
            ("sig_failtest1234",),
        ).fetchone()
    assert row["status"] == "approved", f"premature reject after 1 failure: {row['status']}"
    assert row["tech_fail_count"] == 1

    # Tick 2: fail count 1→2, still approved
    SCH.real_run_tech(max_signals_per_tick=5)
    with ledger() as conn:
        row = conn.execute(
            "SELECT status, tech_fail_count FROM signals WHERE signal_id=?",
            ("sig_failtest1234",),
        ).fetchone()
    assert row["status"] == "approved", f"premature reject after 2 failures: {row['status']}"
    assert row["tech_fail_count"] == 2

    # Tick 3: fail count 2→3, signal must be rejected
    SCH.real_run_tech(max_signals_per_tick=5)
    with ledger() as conn:
        row = conn.execute(
            "SELECT status, tech_fail_count FROM signals WHERE signal_id=?",
            ("sig_failtest1234",),
        ).fetchone()
    assert row["status"] == "rejected", (
        f"signal still approved after 3 failures (status={row['status']}, "
        f"tech_fail_count={row['tech_fail_count']}); should be tech_unprocessable"
    )
    assert row["tech_fail_count"] == 3
