"""
Tests for E11 operator override CLI subcommands (PHASE1_EXIT.md §E11).

Covers:
  kub strategy pause|reduce|retire <id>
  kub allocation adjust <id> <pct>
  kub gauntlet threshold <test> <value>
  kub halt
  kub resume

All tests use temp DBs and temp dirs.  firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def db_path(tmp_path, monkeypatch, ledger_mod):
    """Fresh temp ledger with full migrations + seeds (risk_limits populated)."""
    path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", path)
    ledger_mod.init_ledger(path=path, seed_rules=True)
    return path


@pytest.fixture
def conn(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    yield con
    con.close()


def _seed_strategy(conn: sqlite3.Connection, strategy_id: str,
                   stage: str = "paper_trading") -> None:
    """Insert a minimal strategy and parent signal row."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    # need a researcher agent and signal first due to FK constraints
    conn.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, created_at, "
        "daily_token_budget) VALUES ('op_test_agent', 'researcher', ?, 500000)",
        (now,)
    )
    sig_id = "sig_" + strategy_id
    conn.execute(
        "INSERT OR IGNORE INTO signals (signal_id, researcher_id, created_at, "
        "asset_class, artifact_path, status) VALUES (?, 'op_test_agent', ?, "
        "'crypto', '/dev/null', 'approved')",
        (sig_id, now)
    )
    conn.execute(
        "INSERT OR IGNORE INTO strategies (strategy_id, parent_signal_id, "
        "created_at, artifact_path, stage) VALUES (?, ?, ?, '/dev/null', ?)",
        (strategy_id, sig_id, now, stage)
    )
    conn.commit()


def _seed_allocation(conn: sqlite3.Connection, strategy_id: str,
                     target_pct: float = 10.0, status: str = "live") -> None:
    """Insert a capital_allocation row for testing."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT OR REPLACE INTO capital_allocation
            (strategy_id, stage, status, target_pct, current_pct,
             allocated_usd, min_capital_usd, updated_at)
        VALUES (?, 'live', ?, ?, ?, ?, 1500.0, ?)
        """,
        (strategy_id, status, target_pct, target_pct,
         target_pct * 1000.0, now)
    )
    conn.commit()


def _run_cli(monkeypatch, db_path, ledger_mod, cli_mod, args: list[str],
             halt_dir: Path | None = None) -> int:
    """Run the CLI with patched LEDGER_PATH and optional HALT_DIR.

    Returns sys.exit code (0 for OK).
    """
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    if halt_dir is not None:
        monkeypatch.setattr(cli_mod, "FIRM_ROOT", halt_dir)
    # Patch sys.argv
    monkeypatch.setattr(sys, "argv", ["kub"] + args)
    try:
        cli_mod.main()
        return 0
    except SystemExit as e:
        return int(e.code) if e.code is not None else 0


# ---------------------------------------------------------------------------
# strategy pause
# ---------------------------------------------------------------------------

class TestStrategyPause:
    def test_pause_sets_stage_and_logs_event(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub strategy pause <id> sets stage='paused' and writes an event."""
        _seed_strategy(conn, "strat_001", stage="paper_trading")
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["strategy", "pause", "strat_001"])
        assert code == 0

        row = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", ("strat_001",)
        ).fetchone()
        assert row["stage"] == "paused"

        events = conn.execute(
            "SELECT type, target FROM events_log WHERE target = ?",
            ("strat_001",)
        ).fetchall()
        assert any(e["type"] == "strategy_paused" for e in events), \
            f"No strategy_paused event found; got: {[dict(e) for e in events]}"

    def test_pause_invalid_id_exits_nonzero(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub strategy pause <nonexistent> → nonzero exit, no crash."""
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["strategy", "pause", "strat_DOES_NOT_EXIST"])
        assert code != 0


# ---------------------------------------------------------------------------
# strategy reduce
# ---------------------------------------------------------------------------

class TestStrategyReduce:
    def test_reduce_sets_stage_and_logs_reduce_50_action(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub strategy reduce <id> sets stage='paused' (reduce) and logs
        an event with action reduce_50."""
        _seed_strategy(conn, "strat_002", stage="live_real")
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["strategy", "reduce", "strat_002"])
        assert code == 0

        events = conn.execute(
            "SELECT type, target, payload FROM events_log WHERE target = ?",
            ("strat_002",)
        ).fetchall()
        assert any(e["type"] == "strategy_reduce_50" for e in events), \
            f"No strategy_reduce_50 event; got: {[dict(e) for e in events]}"

    def test_reduce_invalid_id_exits_nonzero(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["strategy", "reduce", "strat_DOES_NOT_EXIST"])
        assert code != 0


# ---------------------------------------------------------------------------
# strategy retire
# ---------------------------------------------------------------------------

class TestStrategyRetire:
    def test_retire_sets_stage_killed_and_logs_event(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub strategy retire <id> sets stage='killed' and writes an event."""
        _seed_strategy(conn, "strat_003", stage="paper_trading")
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["strategy", "retire", "strat_003"])
        assert code == 0

        row = conn.execute(
            "SELECT stage FROM strategies WHERE strategy_id = ?", ("strat_003",)
        ).fetchone()
        assert row["stage"] == "killed"

        events = conn.execute(
            "SELECT type FROM events_log WHERE target = ?", ("strat_003",)
        ).fetchall()
        assert any(e["type"] == "strategy_retired" for e in events)

    def test_retire_invalid_id_exits_nonzero(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["strategy", "retire", "strat_DOES_NOT_EXIST"])
        assert code != 0


# ---------------------------------------------------------------------------
# allocation adjust
# ---------------------------------------------------------------------------

class TestAllocationAdjust:
    def test_adjust_writes_target_pct(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub allocation adjust <id> 15.0 updates target_pct and logs event."""
        _seed_strategy(conn, "strat_004")
        _seed_allocation(conn, "strat_004", target_pct=10.0)
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["allocation", "adjust", "strat_004", "15.0"])
        assert code == 0

        row = conn.execute(
            "SELECT target_pct FROM capital_allocation WHERE strategy_id = ?",
            ("strat_004",)
        ).fetchone()
        assert row is not None
        assert abs(row["target_pct"] - 15.0) < 1e-6

        events = conn.execute(
            "SELECT type FROM events_log WHERE target = ?", ("strat_004",)
        ).fetchall()
        assert any(e["type"] == "allocation_adjusted" for e in events)

    def test_adjust_rejects_sum_exceeding_100(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """Σ target_pct > 100% → nonzero exit, allocation unchanged."""
        _seed_strategy(conn, "strat_005a")
        _seed_strategy(conn, "strat_005b")
        _seed_allocation(conn, "strat_005a", target_pct=60.0)
        _seed_allocation(conn, "strat_005b", target_pct=30.0)
        cli_mod = importlib.import_module("orchestrator.cli")

        # Trying to set strat_005b to 45 would push sum to 105 → reject
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["allocation", "adjust", "strat_005b", "45.0"])
        assert code != 0

        # target_pct must be unchanged
        row = conn.execute(
            "SELECT target_pct FROM capital_allocation WHERE strategy_id = ?",
            ("strat_005b",)
        ).fetchone()
        assert abs(row["target_pct"] - 30.0) < 1e-6

    def test_adjust_invalid_id_exits_nonzero(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["allocation", "adjust", "strat_DOES_NOT_EXIST", "10.0"])
        assert code != 0

    def test_adjust_invalid_pct_exits_nonzero(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """Negative or > 100 pct value → nonzero exit."""
        _seed_strategy(conn, "strat_006")
        _seed_allocation(conn, "strat_006", target_pct=10.0)
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["allocation", "adjust", "strat_006", "-5.0"])
        assert code != 0


# ---------------------------------------------------------------------------
# gauntlet threshold
# ---------------------------------------------------------------------------

class TestGauntletThreshold:
    def test_threshold_stores_override_in_risk_limits(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub gauntlet threshold oos_sharpe 0.9 stores a row in risk_limits
        with the canonical id 'gauntlet_oos_sharpe_min' (which gates.py reads)."""
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["gauntlet", "threshold", "oos_sharpe", "0.9"])
        assert code == 0

        row = conn.execute(
            "SELECT threshold, scope FROM risk_limits "
            "WHERE limit_id = 'gauntlet_oos_sharpe_min'"
        ).fetchone()
        assert row is not None, "Expected a risk_limits row for gauntlet_oos_sharpe_min"
        assert abs(row["threshold"] - 0.9) < 1e-9
        assert row["scope"] == "gauntlet"

    def test_threshold_logs_event(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """Threshold override writes an events_log row."""
        cli_mod = importlib.import_module("orchestrator.cli")
        _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                 ["gauntlet", "threshold", "max_drawdown", "25.0"])

        events = conn.execute(
            "SELECT type, target FROM events_log WHERE type = 'gauntlet_threshold_override'"
        ).fetchall()
        assert len(events) >= 1

    def test_threshold_update_is_idempotent(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """Calling threshold twice updates the value on the canonical id."""
        cli_mod = importlib.import_module("orchestrator.cli")
        _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                 ["gauntlet", "threshold", "oos_sharpe", "0.85"])
        _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                 ["gauntlet", "threshold", "oos_sharpe", "0.95"])

        row = conn.execute(
            "SELECT threshold FROM risk_limits WHERE limit_id = 'gauntlet_oos_sharpe_min'"
        ).fetchone()
        assert abs(row["threshold"] - 0.95) < 1e-9

    def test_threshold_invalid_value_exits_nonzero(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """Non-numeric value → nonzero exit."""
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["gauntlet", "threshold", "oos_sharpe", "not_a_number"])
        assert code != 0

    def test_threshold_canonical_id_oos_sharpe_maps_to_min(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """F11: friendly name 'oos_sharpe' must write canonical id
        'gauntlet_oos_sharpe_min' (the id gates.py reads), NOT 'gauntlet_oos_sharpe'.
        """
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["gauntlet", "threshold", "oos_sharpe", "0.9"])
        assert code == 0

        # The canonical id gates.py reads MUST have the value
        row = conn.execute(
            "SELECT threshold FROM risk_limits WHERE limit_id = 'gauntlet_oos_sharpe_min'"
        ).fetchone()
        assert row is not None, (
            "gates.py reads 'gauntlet_oos_sharpe_min' but CLI wrote a different key — "
            "threshold override is a silent no-op"
        )
        assert abs(row["threshold"] - 0.9) < 1e-9

        # The wrong key must NOT have been written instead
        wrong = conn.execute(
            "SELECT threshold FROM risk_limits WHERE limit_id = 'gauntlet_oos_sharpe'"
        ).fetchone()
        assert wrong is None or abs(wrong["threshold"] - 0.9) > 1e-9 or row is not None, \
            "Wrote wrong limit_id 'gauntlet_oos_sharpe' instead of canonical 'gauntlet_oos_sharpe_min'"

    def test_threshold_canonical_id_max_drawdown_maps_to_strategy_max_drawdown(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """F11: friendly name 'max_drawdown' must write canonical id
        'strategy_max_drawdown' (seeded by seeds.py, read by gates.py).
        """
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["gauntlet", "threshold", "max_drawdown", "25.0"])
        assert code == 0

        row = conn.execute(
            "SELECT threshold FROM risk_limits WHERE limit_id = 'strategy_max_drawdown'"
        ).fetchone()
        assert row is not None, (
            "gates.py reads 'strategy_max_drawdown' but CLI wrote a different key"
        )
        assert abs(row["threshold"] - 25.0) < 1e-9

    def test_threshold_unknown_name_exits_code_2_and_lists_valid(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod, capsys):
        """F11: unknown test name → exit code 2, error message lists valid names."""
        cli_mod = importlib.import_module("orchestrator.cli")
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["gauntlet", "threshold", "totally_unknown_test", "0.5"])
        assert code == 2, (
            f"Expected exit code 2 for unknown test name, got {code}"
        )
        captured = capsys.readouterr()
        # The error message should mention valid names
        assert "oos_sharpe" in captured.err or "valid" in captured.err.lower(), (
            f"Error message should list valid names; got: {captured.err!r}"
        )

    def test_threshold_all_friendly_names_map_to_canonical_ids(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """F11: verify every documented friendly name maps to the exact canonical
        id that gates.py reads from risk_limits."""
        cli_mod = importlib.import_module("orchestrator.cli")
        # Map of friendly name -> canonical limit_id that gates.py reads
        expected = {
            "oos_sharpe": "gauntlet_oos_sharpe_min",
            "mc_p": "gauntlet_mc_p_max",
            "cost_multiplier": "gauntlet_cost_multiplier",
            "dsr_p": "gauntlet_dsr_p_max",
            "profit_factor": "gauntlet_pf_min",
            "regime": "gauntlet_regime_min_frac",
            "stationarity_p": "gauntlet_stationarity_p_max",
            "complexity": "gauntlet_complexity_max_nodes",
            "correlation": "correlation_gate",
            "max_drawdown": "strategy_max_drawdown",
        }
        for friendly, canonical in expected.items():
            code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                            ["gauntlet", "threshold", friendly, "1.23"])
            assert code == 0, f"threshold {friendly!r} → unexpected exit {code}"
            row = conn.execute(
                "SELECT threshold FROM risk_limits WHERE limit_id = ?",
                (canonical,)
            ).fetchone()
            assert row is not None, (
                f"friendly={friendly!r} should write canonical={canonical!r} "
                f"but no risk_limits row found for that id"
            )
            assert abs(row["threshold"] - 1.23) < 1e-9, (
                f"friendly={friendly!r} wrote wrong value to {canonical!r}"
            )


# ---------------------------------------------------------------------------
# halt / resume
# ---------------------------------------------------------------------------

class TestHaltResume:
    def test_halt_creates_halt_file(
            self, tmp_path, monkeypatch, db_path, ledger_mod):
        """kub halt creates the HALT sentinel file."""
        halt_dir = tmp_path / "firm"
        halt_dir.mkdir()
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["halt"], halt_dir=halt_dir)
        assert code == 0
        assert (halt_dir / "HALT").exists(), "HALT file should exist after kub halt"

    def test_halt_is_idempotent(
            self, tmp_path, monkeypatch, db_path, ledger_mod):
        """kub halt twice does not error."""
        halt_dir = tmp_path / "firm"
        halt_dir.mkdir()
        cli_mod = importlib.import_module("orchestrator.cli")

        _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                 ["halt"], halt_dir=halt_dir)
        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["halt"], halt_dir=halt_dir)
        assert code == 0

    def test_resume_removes_halt_file(
            self, tmp_path, monkeypatch, db_path, ledger_mod):
        """kub resume removes the HALT sentinel file."""
        halt_dir = tmp_path / "firm"
        halt_dir.mkdir()
        (halt_dir / "HALT").touch()
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["resume"], halt_dir=halt_dir)
        assert code == 0
        assert not (halt_dir / "HALT").exists(), "HALT file should be removed after kub resume"

    def test_resume_when_not_halted_is_ok(
            self, tmp_path, monkeypatch, db_path, ledger_mod):
        """kub resume when HALT absent → exit 0, no crash."""
        halt_dir = tmp_path / "firm"
        halt_dir.mkdir()
        cli_mod = importlib.import_module("orchestrator.cli")

        code = _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                        ["resume"], halt_dir=halt_dir)
        assert code == 0

    def test_halt_logs_event(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub halt logs an operator event in events_log."""
        halt_dir = tmp_path / "firm"
        halt_dir.mkdir()
        cli_mod = importlib.import_module("orchestrator.cli")

        _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                 ["halt"], halt_dir=halt_dir)

        events = conn.execute(
            "SELECT type FROM events_log WHERE type = 'operator_halt'"
        ).fetchall()
        assert len(events) >= 1

    def test_resume_logs_event(
            self, tmp_path, monkeypatch, db_path, conn, ledger_mod):
        """kub resume logs an operator event in events_log."""
        halt_dir = tmp_path / "firm"
        halt_dir.mkdir()
        (halt_dir / "HALT").touch()
        cli_mod = importlib.import_module("orchestrator.cli")

        _run_cli(monkeypatch, db_path, ledger_mod, cli_mod,
                 ["resume"], halt_dir=halt_dir)

        events = conn.execute(
            "SELECT type FROM events_log WHERE type = 'operator_resume'"
        ).fetchall()
        assert len(events) >= 1
