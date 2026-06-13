"""E12 — Phase-2 research-loop pipeline wiring (KUBERA_V2_DESIGN.md §3/§3b/§4).

RED-first per CLAUDE.md bug loop. The pipeline wires:

    select_mode -> researcher dispatch -> (in-tool pre-flight) -> gauntlet
      -> code_review -> paper ; near-miss -> variation queue ; outcomes -> learn

The whole loop MUST run end-to-end in MOCK mode with ZERO live claude calls
(run_agent_session is never reached in mock mode). These tests pin that contract.

All writes go to a temp ledger (tmp_path). firm/ledger.db is NEVER opened
read-write here.
"""
from __future__ import annotations

import importlib
import random
import sqlite3

import numpy as np
import pandas as pd
import pytest

from orchestrator import scheduler as sched
from gauntlet.gates import GauntletReport


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_path(tmp_path, monkeypatch):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=True)
    return db_path


@pytest.fixture
def conn(ledger_path):
    c = sqlite3.connect(ledger_path)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def _pass_report(strategy_id: str) -> GauntletReport:
    return GauntletReport(
        strategy_id=strategy_id,
        run_id="run-pass",
        rejected_pre_gate=False,
        book_corr=0.0,
        book_corr_pass=True,
        mandatory_passed=5,
        quality_passed=3,
        tests_passed=8,
        overall_pass=True,
        classification="pass",
    )


def _near_miss_report(strategy_id: str) -> GauntletReport:
    return GauntletReport(
        strategy_id=strategy_id,
        run_id="run-nm",
        rejected_pre_gate=False,
        book_corr=0.0,
        book_corr_pass=True,
        mandatory_passed=4,
        quality_passed=2,
        tests_passed=6,
        overall_pass=False,
        classification="near_miss",
        nearest_miss="cost_sens",
        nearest_margin=-0.05,
        cost_sens_pass=False,
    )


def _ms_grid(n=48):
    """Integer-ms epoch hourly grid — the paper engine's grid convention."""
    start = 1_767_225_600_000  # 2026-01-01T00:00:00Z in ms
    return pd.Index([start + i * 3_600_000 for i in range(n)], name="t_open")


def _positions(n=48):
    return pd.DataFrame({"BTC": np.full(n, 0.1)}, index=_ms_grid(n))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_mock_tick_drives_survivor_researcher_to_paper(conn):
    """A full mock-mode tick drives one synthetic strategy
    researcher -> gauntlet -> code_review -> paper with NO real LLM call."""
    rng = random.Random(7)

    # Inject a gauntlet runner returning a PASS report (the gauntlet numeric
    # engine is covered by its own suite — here we test ROUTING). The fill
    # source is a deterministic stub so paper persistence is exercised.
    positions = _positions()

    def fake_gauntlet(conn_, strategy):
        return _pass_report(strategy["strategy_id"]), positions

    summary = sched.run_research_tick(
        conn,
        rng=rng,
        mock=True,
        gauntlet_runner=fake_gauntlet,
        fill_source=_FILL,
    )

    assert summary["mock"] is True
    assert summary["mode"] in ("new_hypothesis", "variation", "combination")
    assert summary["strategy_id"]
    assert summary["preflight"] == "passed"
    assert summary["gauntlet"] == "pass"
    assert summary["code_review"] == "pass"
    assert summary["paper_ticked"] is True
    # No live claude call: the pipeline never recorded an llm dispatch event.
    assert summary.get("llm_calls", 0) == 0

    sid = summary["strategy_id"]
    # paper_equity rows were persisted for the survivor.
    n_eq = conn.execute(
        "SELECT COUNT(*) FROM paper_equity WHERE strategy_id = ?", (sid,)
    ).fetchone()[0]
    assert n_eq > 0

    # Every routing step logged a research_pipeline event.
    n_ev = conn.execute(
        "SELECT COUNT(*) FROM events_log WHERE type = 'research_pipeline'"
    ).fetchone()[0]
    assert n_ev >= 1


def test_near_miss_lands_in_variation_queue(conn):
    """A near-miss gauntlet outcome enqueues a variation (queue depth grows)
    and records a strategy_outcomes row for Learn."""
    from research import mode_select

    rng = random.Random(3)
    positions = _positions()

    def fake_gauntlet(conn_, strategy):
        return _near_miss_report(strategy["strategy_id"]), positions

    before = mode_select.variation_queue_depth(conn)

    summary = sched.run_research_tick(
        conn,
        rng=rng,
        mock=True,
        gauntlet_runner=fake_gauntlet,
    )

    assert summary["gauntlet"] == "near_miss"
    assert summary["variation_enqueued"] is True
    assert summary["paper_ticked"] is False

    after = mode_select.variation_queue_depth(conn)
    assert after == before + 1

    # An outcome was recorded for the Learn module.
    n_out = conn.execute(
        "SELECT COUNT(*) FROM strategy_outcomes WHERE strategy_id = ?",
        (summary["strategy_id"],),
    ).fetchone()[0]
    assert n_out >= 1


def test_mock_tick_makes_no_live_claude_call(conn, monkeypatch):
    """Hard invariant: run_agent_session is NEVER reached in a mock tick."""
    import orchestrator.agent_runtime as art

    def _boom(*a, **k):
        raise AssertionError("run_agent_session called in mock mode!")

    monkeypatch.setattr(art, "run_agent_session", _boom)
    # Also guard the symbol code_review imported, if it re-exports.
    import research.code_review as cr
    monkeypatch.setattr(cr, "run_agent_session", _boom, raising=False)

    rng = random.Random(1)
    positions = _positions()

    def fake_gauntlet(conn_, strategy):
        return _pass_report(strategy["strategy_id"]), positions

    # Should not raise — proves no run_agent_session call on the mock path.
    summary = sched.run_research_tick(
        conn, rng=rng, mock=True, gauntlet_runner=fake_gauntlet,
        fill_source=_FILL,
    )
    assert summary["strategy_id"]


class _DetFill:
    def simulate(self, positions, *, conn, execution_style, as_of=None):
        from paper.engine import PaperSimResult
        grid = positions.index
        eq = pd.Series(np.linspace(1.0, 1.02, len(grid)), index=grid)
        net = eq.pct_change().fillna(0.0)
        return PaperSimResult(
            net_returns=net, gross_returns=net, equity_curve=eq,
            final_weights=positions.iloc[-1],
            n_trades=1, turnover=0.1, total_fees=0.0, total_funding=0.0,
            annualized_cost_drag=0.0, max_drawdown=0.0, sharpe=1.2,
        )


_FILL = _DetFill()
