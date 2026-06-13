"""E12 — Phase-2 operator CLI (KUBERA_V2_DESIGN.md §3/§4/§6).

RED-first per CLAUDE.md bug loop. Commands under test:

    kub research weights [--recompute]   show / operator recompute
    kub paper status                     per-strategy track record + ramp eligibility
    kub strategy signoff <id> --name X   HUMAN paper->live gate
    kub lessons [--type T]               list lessons

Every action logs an event. Signoff REFUSES an ineligible strategy and
SUCCEEDS (recording signoff_by) on an eligible one.

All writes go to a temp ledger (tmp_path). firm/ledger.db is NEVER opened
read-write here.
"""
from __future__ import annotations

import importlib
import json
import sqlite3

import pytest

from orchestrator import cli


@pytest.fixture
def ledger_path(tmp_path, monkeypatch):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    # cli imports LEDGER_PATH by value at import time and uses ledger() which
    # resolves it lazily; patch the module attr the cli's ledger() reads.
    monkeypatch.setattr(cli, "LEDGER_PATH", db_path, raising=False)
    ledger_mod.init_ledger(path=db_path, seed_rules=True)
    return db_path


def _run(argv):
    args = cli.build_parser().parse_args(argv)
    args.func(args)


def _conn(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


# ---------------------------------------------------------------------------
# research weights
# ---------------------------------------------------------------------------

def test_research_weights_show(ledger_path, capsys):
    _run(["research", "weights"])
    out = capsys.readouterr().out
    assert "new_hypothesis" in out
    assert "variation" in out
    assert "combination" in out


def test_research_weights_recompute_logs_event(ledger_path, capsys):
    _run(["research", "weights", "--recompute"])
    c = _conn(ledger_path)
    n = c.execute(
        "SELECT COUNT(*) FROM events_log WHERE type = 'allocation_updated'"
    ).fetchone()[0]
    c.close()
    assert n >= 1


# ---------------------------------------------------------------------------
# paper status
# ---------------------------------------------------------------------------

def test_paper_status_lists_track_record_and_eligibility(ledger_path, capsys):
    c = _conn(ledger_path)
    c.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status) VALUES ('sig_p', 'r', '2026-01-01T00:00:00Z', "
        "'crypto', '/tmp/x.py', 'submitted')"
    )
    c.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "artifact_path, paper_sharpe, paper_days_completed, paper_pnl_usd, "
        "created_at) VALUES ('STRAT_P', 'sig_p', 'paper_trading', '/tmp/p.py', "
        "1.1, 35, 1234.0, '2026-01-01T00:00:00Z')"
    )
    c.commit()
    c.close()

    _run(["paper", "status"])
    out = capsys.readouterr().out
    assert "STRAT_P" in out
    # ramp eligibility column present (eligible / not-eligible token).
    assert "eligible" in out.lower()


# ---------------------------------------------------------------------------
# strategy signoff (human paper -> live gate)
# ---------------------------------------------------------------------------

def _seed_strategy(path, *, stage, sharpe, days, trades):
    c = _conn(path)
    c.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status) VALUES ('sig_s', 'r', '2026-01-01T00:00:00Z', "
        "'crypto', '/tmp/x.py', 'submitted')"
    )
    c.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "artifact_path, paper_sharpe, paper_days_completed, paper_pnl_usd, "
        "created_at) VALUES ('STRAT_S', 'sig_s', ?, '/tmp/s.py', ?, ?, 100.0, "
        "'2026-01-01T00:00:00Z')",
        (stage, sharpe, days),
    )
    c.execute(
        "INSERT INTO capital_allocation (strategy_id, stage, status, target_pct, "
        "current_pct, trade_count, updated_at) VALUES ('STRAT_S', ?, 'paper', "
        "0.0, 0.0, ?, '2026-01-01T00:00:00Z')",
        (stage, trades),
    )
    c.commit()
    c.close()


def test_signoff_refuses_ineligible(ledger_path):
    # Not enough paper days/trades/sharpe -> not signoff-eligible.
    _seed_strategy(ledger_path, stage="paper_trading", sharpe=0.5, days=10, trades=5)
    with pytest.raises(SystemExit) as ei:
        _run(["strategy", "signoff", "STRAT_S", "--name", "sohan"])
    assert ei.value.code != 0

    c = _conn(ledger_path)
    row = c.execute(
        "SELECT signoff_by FROM capital_allocation WHERE strategy_id = 'STRAT_S'"
    ).fetchone()
    c.close()
    assert row["signoff_by"] is None


def _seed_detection_rate(path, rate):
    """Record a seeded-bug detection rate in system_metrics (latest run)."""
    c = _conn(path)
    detected = round(rate * 10)
    c.execute(
        "INSERT INTO system_metrics (metric, value, recorded_at, context) "
        "VALUES ('code_reviewer_seeded_detection_rate', ?, '2026-06-13T00:00:00Z', ?)",
        (rate, json.dumps({"detected": detected, "total": 10})),
    )
    c.commit()
    c.close()


def test_signoff_refuses_when_seeded_detection_gate_below_threshold(ledger_path):
    # Strategy IS §4-ramp eligible (days/trades/sharpe all pass), but the code
    # reviewer's seeded-bug detection rate is 0.7 (< 8/10). E7 / README require
    # this to BLOCK the next paper->live promotion. Signoff must refuse.
    _seed_strategy(ledger_path, stage="paper_trading", sharpe=1.2, days=35, trades=40)
    _seed_detection_rate(ledger_path, 0.7)

    with pytest.raises(SystemExit) as ei:
        _run(["strategy", "signoff", "STRAT_S", "--name", "sohan"])
    assert ei.value.code == 2

    c = _conn(ledger_path)
    row = c.execute(
        "SELECT signoff_by FROM capital_allocation WHERE strategy_id = 'STRAT_S'"
    ).fetchone()
    c.close()
    # Promotion must NOT have been recorded.
    assert row["signoff_by"] is None


def test_signoff_refuses_when_seeded_bench_never_run(ledger_path):
    # Conservative block: ramp-eligible but the bench has never been run, so the
    # detection rate is unknown -> signoff must refuse.
    _seed_strategy(ledger_path, stage="paper_trading", sharpe=1.2, days=35, trades=40)
    with pytest.raises(SystemExit) as ei:
        _run(["strategy", "signoff", "STRAT_S", "--name", "sohan"])
    assert ei.value.code == 2

    c = _conn(ledger_path)
    row = c.execute(
        "SELECT signoff_by FROM capital_allocation WHERE strategy_id = 'STRAT_S'"
    ).fetchone()
    c.close()
    assert row["signoff_by"] is None


def _seed_strategy_with_target_pct(path, *, stage, sharpe, days, trades, target_pct):
    c = _conn(path)
    c.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
        "artifact_path, status) VALUES ('sig_s', 'r', '2026-01-01T00:00:00Z', "
        "'crypto', '/tmp/x.py', 'submitted')"
    )
    c.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "artifact_path, paper_sharpe, paper_days_completed, paper_pnl_usd, "
        "created_at) VALUES ('STRAT_S', 'sig_s', ?, '/tmp/s.py', ?, ?, 100.0, "
        "'2026-01-01T00:00:00Z')",
        (stage, sharpe, days),
    )
    c.execute(
        "INSERT INTO capital_allocation (strategy_id, stage, status, target_pct, "
        "current_pct, trade_count, updated_at) VALUES ('STRAT_S', ?, 'paper', "
        "?, 0.0, ?, '2026-01-01T00:00:00Z')",
        (stage, target_pct, trades),
    )
    c.commit()
    c.close()


def test_signoff_refuses_when_sum_live_target_pct_exceeds_100(ledger_path):
    # §4 invariant: Σ target_pct of LIVE strategies ≤ 100%, enforced on EVERY
    # promotion. cmd_strategy_signoff IS the paper->live promotion. A live
    # strategy A holds 80%; eligible paper strategy B carries target_pct=50.
    # Flipping B to status='live' would push Σ(live)=130% > 100%. Signoff MUST
    # refuse, and capital_allocation must be unchanged on refusal.
    c = _conn(ledger_path)
    c.execute(
        "INSERT INTO capital_allocation (strategy_id, stage, status, target_pct, "
        "current_pct, updated_at) VALUES ('STRAT_A', 'live_real', 'live', 80.0, "
        "80.0, '2026-01-01T00:00:00Z')"
    )
    c.commit()
    c.close()

    # B is fully signoff-eligible (days/trades/sharpe) and the detection gate
    # passes — the ONLY thing that should stop it is the Σ invariant.
    _seed_strategy_with_target_pct(
        ledger_path, stage="paper_trading", sharpe=1.2, days=35, trades=40,
        target_pct=50.0,
    )
    _seed_detection_rate(ledger_path, 1.0)

    with pytest.raises(SystemExit) as ei:
        _run(["strategy", "signoff", "STRAT_S", "--name", "sohan"])
    assert ei.value.code != 0

    c = _conn(ledger_path)
    rowB = c.execute(
        "SELECT status, signoff_by FROM capital_allocation WHERE strategy_id = 'STRAT_S'"
    ).fetchone()
    sum_live = c.execute(
        "SELECT COALESCE(SUM(target_pct), 0.0) FROM capital_allocation "
        "WHERE status = 'live'"
    ).fetchone()[0]
    c.close()
    # B must NOT have been promoted, and the live Σ must remain at A's 80%.
    assert rowB["status"] == "paper"
    assert rowB["signoff_by"] is None
    assert sum_live <= 100.0 + 1e-9
    assert abs(sum_live - 80.0) < 1e-6


def test_signoff_refuses_wrong_stage(ledger_path):
    # Bug: cmd_strategy_signoff never checked strategy.stage, so a strategy in
    # 'backtested' (or any other non-live_pending_signoff stage) with passing
    # ramp metrics would be promoted. This test confirms the gate is enforced.
    _seed_strategy(ledger_path, stage="backtested", sharpe=1.2, days=35, trades=40)
    _seed_detection_rate(ledger_path, 1.0)
    with pytest.raises(SystemExit) as ei:
        _run(["strategy", "signoff", "STRAT_S", "--name", "sohan"])
    assert ei.value.code == 2

    c = _conn(ledger_path)
    row = c.execute(
        "SELECT signoff_by FROM capital_allocation WHERE strategy_id = 'STRAT_S'"
    ).fetchone()
    c.close()
    assert row["signoff_by"] is None


def test_signoff_succeeds_on_eligible_records_signoff_by(ledger_path, capsys):
    _seed_strategy(ledger_path, stage="live_pending_signoff", sharpe=1.2, days=35, trades=40)
    _seed_detection_rate(ledger_path, 1.0)
    _run(["strategy", "signoff", "STRAT_S", "--name", "sohan"])

    c = _conn(ledger_path)
    alloc = c.execute(
        "SELECT signoff_by, promoted_at FROM capital_allocation "
        "WHERE strategy_id = 'STRAT_S'"
    ).fetchone()
    n_ev = c.execute(
        "SELECT COUNT(*) FROM events_log WHERE type = 'strategy_signoff'"
    ).fetchone()[0]
    c.close()
    assert alloc["signoff_by"] == "sohan"
    assert alloc["promoted_at"] is not None
    assert n_ev >= 1


def test_signoff_updates_strategies_stage_to_live_real(ledger_path):
    """BUG: cmd_strategy_signoff did not UPDATE strategies.stage to 'live_real'.
    After signoff, strategies.stage must be 'live_real' and a transitions row
    must exist recording live_pending_signoff -> live_real (mirroring what
    cmd_human_approve_live writes at lines 348-350).
    """
    _seed_strategy(ledger_path, stage="live_pending_signoff", sharpe=1.2, days=35, trades=40)
    _seed_detection_rate(ledger_path, 1.0)
    _run(["strategy", "signoff", "STRAT_S", "--name", "sohan"])

    c = _conn(ledger_path)
    strat = c.execute(
        "SELECT stage FROM strategies WHERE strategy_id = 'STRAT_S'"
    ).fetchone()
    trans = c.execute(
        "SELECT from_status, to_status, actor FROM transitions "
        "WHERE entity_id = 'STRAT_S' AND entity_type = 'strategy'"
    ).fetchone()
    c.close()

    assert strat["stage"] == "live_real", (
        f"strategies.stage was '{strat['stage']}', expected 'live_real'"
    )
    assert trans is not None, "No transitions row written for signoff"
    assert trans["from_status"] == "live_pending_signoff"
    assert trans["to_status"] == "live_real"
    assert "sohan" in trans["actor"]


# ---------------------------------------------------------------------------
# lessons
# ---------------------------------------------------------------------------

def test_lessons_list_and_type_filter(ledger_path, capsys):
    c = _conn(ledger_path)
    c.execute(
        "INSERT INTO lessons (lesson_id, created_at, lesson_type, title, "
        "observation, half_life_days, importance) VALUES "
        "('L1', '2026-01-01T00:00:00Z', 'gauntlet_rejection', 'cost too high', "
        "'obs', 60, 2.0)"
    )
    c.execute(
        "INSERT INTO lessons (lesson_id, created_at, lesson_type, title, "
        "observation, half_life_days, importance) VALUES "
        "('L2', '2026-01-01T00:00:00Z', 'paper_failure', 'drawdown', "
        "'obs', 30, 2.0)"
    )
    c.commit()
    c.close()

    _run(["lessons"])
    out = capsys.readouterr().out
    assert "L1" in out and "L2" in out

    _run(["lessons", "--type", "paper_failure"])
    out2 = capsys.readouterr().out
    assert "L2" in out2 and "L1" not in out2
