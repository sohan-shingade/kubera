"""Near-miss auto-variation + combination pipeline (E9) — RED-first per CLAUDE.md.

Covers exit box E9 (`research/variation.py`, KUBERA_V2_DESIGN.md §3 Mutation
Budget + §3b Fix 6 Near-Miss Auto-Variation Pipeline + §3b Fix 2 classification):

  - classify_failure(gauntlet_result) -> failure_kind routes the SPECIFIC failed
    test to a targeted variation kind (cost / regime / stationarity / profit_factor),
    per the Fix 6 mapping (cost->reduce turnover, regime->add filter,
    stationarity->use returns, PF->tighten entry/stop).
  - build_variation_task(conn, strategy_id) emits the Fix 6 prompt shape: the
    specific failed test + actual/threshold/margin + root cause + targeted
    approaches + remaining budget.
  - Mutation budget: max 5 variations per source factor. The 6th is REFUSED
    ("fully explored"). source_factor_id links variations to parent;
    variation_count is tracked on the parent.
  - Parameter-only changes are NOT an LLM task — routed/flagged to Optuna,
    out of scope here.
  - enqueue_variation pushes the variation onto the queue mode_select reads
    (experience_store near_miss rows under budget) — coordinating with
    research/mode_select.variation_queue_depth.
  - Combination mode pairs only factors with pairwise corr < 0.3 from
    factor_correlations; it never pairs corr >= 0.3 factors.

All tests use temp DBs via orchestrator.ledger.init_ledger (migration 10 seeds
the Phase-2 tables). firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import sqlite3

import pytest


@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def variation():
    return importlib.import_module("research.variation")


@pytest.fixture
def mode_select():
    return importlib.import_module("research.mode_select")


@pytest.fixture
def conn(tmp_path, ledger_mod):
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


# A gauntlet_result row whose single mandatory failure is cost sensitivity
# (cost_sens_sharpe -0.07, threshold > 0). Mandatory 4/5, quality fine.
def _insert_gauntlet(conn, strategy_id, **overrides):
    row = {
        "strategy_id": strategy_id,
        "run_id": "r1",
        "oos_sharpe": 1.12,
        "oos_sharpe_pass": 1,
        "oos_sharpe_margin": 0.32,
        "monte_carlo_p": 0.01,
        "monte_carlo_pass": 1,
        "max_drawdown": 0.12,
        "max_dd_pass": 1,
        "cost_sens_sharpe": -0.07,
        "cost_sens_pass": 0,
        "deflated_sharpe_p": 0.02,
        "dsr_pass": 1,
        "profit_factor": 1.7,
        "pf_pass": 1,
        "regime_score": 0.7,
        "regime_pass": 1,
        "stationarity_p": 0.01,
        "stationarity_pass": 1,
        "mandatory_passed": 4,
        "quality_passed": 3,
        "tests_passed": 7,
        "overall_pass": 0,
        "nearest_miss": "cost_sensitivity",
        "nearest_margin": -0.07,
        "classification": "near_miss",
        "created_at": "2026-06-13T00:00:00+00:00",
    }
    row.update(overrides)
    cols = ", ".join(row)
    qs = ", ".join("?" for _ in row)
    conn.execute(
        f"INSERT INTO gauntlet_results ({cols}) VALUES ({qs})",
        tuple(row.values()),
    )
    conn.commit()
    return conn.execute(
        "SELECT * FROM gauntlet_results WHERE strategy_id = ? AND run_id = ?",
        (strategy_id, "r1"),
    ).fetchone()


# ---------------------------------------------------------------------------
# classify_failure: route the specific failed test -> variation kind
# ---------------------------------------------------------------------------

def test_classify_failure_cost_sensitivity(variation):
    gr = {"nearest_miss": "cost_sensitivity", "cost_sens_pass": 0}
    assert variation.classify_failure(gr) == "cost"


def test_classify_failure_regime(variation):
    gr = {"nearest_miss": "regime", "regime_pass": 0}
    assert variation.classify_failure(gr) == "regime"


def test_classify_failure_stationarity(variation):
    gr = {"nearest_miss": "stationarity", "stationarity_pass": 0}
    assert variation.classify_failure(gr) == "stationarity"


def test_classify_failure_profit_factor(variation):
    gr = {"nearest_miss": "profit_factor", "pf_pass": 0}
    assert variation.classify_failure(gr) == "profit_factor"


# ---------------------------------------------------------------------------
# build_variation_task: Fix 6 prompt shape on a single cost-sensitivity miss
# ---------------------------------------------------------------------------

def test_near_miss_cost_failure_produces_reduce_turnover_task(conn, variation):
    _insert_gauntlet(conn, "strat-A")
    # register the parent factor so the task can link + track budget
    variation.register_source_factor(conn, "strat-A")

    task = variation.build_variation_task(conn, "strat-A")

    assert task["mode"] == "variation"
    assert task["source_factor_id"] == "strat-A"
    assert task["failure_kind"] == "cost"
    # the SPECIFIC failed test + its value/threshold/margin
    assert task["failed_test"] == "cost_sensitivity"
    assert task["margin"] == pytest.approx(-0.07)
    # the targeted approach is reduce-turnover, not a generic retry
    blob = (task["instructions"] + " " + " ".join(task["approaches"])).lower()
    assert "turnover" in blob
    # remaining budget surfaced for the researcher
    assert task["remaining_variations"] == variation.VARIATION_BUDGET


def test_regime_failure_routes_to_add_filter(conn, variation):
    _insert_gauntlet(
        conn, "strat-R",
        cost_sens_pass=1, regime_pass=0, regime_score=0.33,
        nearest_miss="regime", nearest_margin=-0.10,
    )
    variation.register_source_factor(conn, "strat-R")
    task = variation.build_variation_task(conn, "strat-R")
    assert task["failure_kind"] == "regime"
    blob = (task["instructions"] + " " + " ".join(task["approaches"])).lower()
    assert "filter" in blob


def test_stationarity_failure_routes_to_use_returns(conn, variation):
    _insert_gauntlet(
        conn, "strat-S",
        cost_sens_pass=1, stationarity_pass=0, stationarity_p=0.4,
        nearest_miss="stationarity", nearest_margin=-0.35,
    )
    variation.register_source_factor(conn, "strat-S")
    task = variation.build_variation_task(conn, "strat-S")
    assert task["failure_kind"] == "stationarity"
    blob = (task["instructions"] + " " + " ".join(task["approaches"])).lower()
    assert "return" in blob


def test_pf_failure_routes_to_tighten_entry_stop(conn, variation):
    _insert_gauntlet(
        conn, "strat-P",
        cost_sens_pass=1, pf_pass=0, profit_factor=1.48,
        nearest_miss="profit_factor", nearest_margin=-0.02,
    )
    variation.register_source_factor(conn, "strat-P")
    task = variation.build_variation_task(conn, "strat-P")
    assert task["failure_kind"] == "profit_factor"
    blob = (task["instructions"] + " " + " ".join(task["approaches"])).lower()
    assert "stop" in blob or "entry" in blob


# ---------------------------------------------------------------------------
# Mutation budget: the 6th variation on one source factor is refused
# ---------------------------------------------------------------------------

def test_sixth_variation_is_refused_fully_explored(conn, variation):
    _insert_gauntlet(conn, "strat-B")
    variation.register_source_factor(conn, "strat-B")
    # 5 variations allowed
    for i in range(variation.VARIATION_BUDGET):
        variation.enqueue_variation(conn, "strat-B")
    # 6th must be refused
    with pytest.raises(variation.BudgetExhausted) as exc:
        variation.enqueue_variation(conn, "strat-B")
    assert "fully explored" in str(exc.value).lower()


def test_budget_tracked_via_variation_count(conn, variation):
    _insert_gauntlet(conn, "strat-C")
    variation.register_source_factor(conn, "strat-C")
    variation.enqueue_variation(conn, "strat-C")
    variation.enqueue_variation(conn, "strat-C")
    row = conn.execute(
        "SELECT variation_count FROM experience_store WHERE entry_id = ?",
        ("strat-C",),
    ).fetchone()
    assert row["variation_count"] == 2


def test_enqueued_variation_links_to_parent_and_feeds_queue(
    conn, variation, mode_select
):
    _insert_gauntlet(conn, "strat-D")
    variation.register_source_factor(conn, "strat-D")
    before = mode_select.variation_queue_depth(conn)
    variation.enqueue_variation(conn, "strat-D")
    after = mode_select.variation_queue_depth(conn)
    # the new near_miss queue row is what mode_select reads
    assert after == before + 1
    child = conn.execute(
        "SELECT source_factor_id FROM experience_store "
        "WHERE entry_type = 'near_miss' AND source_factor_id = ?",
        ("strat-D",),
    ).fetchone()
    assert child is not None


def test_build_variation_task_refuses_when_fully_explored(conn, variation):
    _insert_gauntlet(conn, "strat-E")
    variation.register_source_factor(conn, "strat-E")
    for _ in range(variation.VARIATION_BUDGET):
        variation.enqueue_variation(conn, "strat-E")
    with pytest.raises(variation.BudgetExhausted):
        variation.build_variation_task(conn, "strat-E")


# ---------------------------------------------------------------------------
# Parameter-only changes are NOT an LLM task (route/flag to Optuna)
# ---------------------------------------------------------------------------

def test_parameter_only_change_is_not_an_llm_task(variation):
    # A parameter-only tweak must be flagged as Optuna, not emitted as a task.
    assert variation.is_parameter_only("threshold") is True
    assert variation.is_parameter_only("structural") is False
    routed = variation.route_parameter_change("strat-X")
    assert routed["target"] == "optuna"
    assert routed["llm_task"] is False


# ---------------------------------------------------------------------------
# Combination mode: only pairs factors with pairwise corr < 0.3
# ---------------------------------------------------------------------------

def _add_factor(conn, fid, name="f"):
    conn.execute(
        "INSERT INTO factor_registry (factor_id, name, status) VALUES (?, ?, 'active')",
        (fid, name),
    )


def _add_corr(conn, a, b, c):
    conn.execute(
        "INSERT INTO factor_correlations (factor_a, factor_b, correlation, computed_at) "
        "VALUES (?, ?, ?, '2026-06-13T00:00:00+00:00')",
        (a, b, c),
    )


def test_combination_pairs_only_low_corr_factors(conn, variation):
    for fid in ("f1", "f2", "f3"):
        _add_factor(conn, fid)
    _add_corr(conn, "f1", "f2", 0.1)   # eligible (<0.3)
    _add_corr(conn, "f1", "f3", 0.8)   # ineligible
    _add_corr(conn, "f2", "f3", 0.9)   # ineligible
    conn.commit()

    task = variation.build_combination_task(conn)
    assert task["mode"] == "combination"
    factors = set(task["factor_ids"])
    assert factors == {"f1", "f2"}
    assert task["correlation"] < variation.CORR_MAX


def test_combination_refuses_when_no_low_corr_pair(conn, variation):
    for fid in ("g1", "g2"):
        _add_factor(conn, fid)
    _add_corr(conn, "g1", "g2", 0.55)  # too correlated
    conn.commit()
    assert variation.build_combination_task(conn) is None


def test_combination_never_pairs_high_corr(conn, variation):
    for fid in ("h1", "h2", "h3"):
        _add_factor(conn, fid)
    _add_corr(conn, "h1", "h2", 0.35)  # just over threshold -> ineligible
    _add_corr(conn, "h1", "h3", 0.2)   # eligible
    _add_corr(conn, "h2", "h3", 0.25)  # eligible
    conn.commit()
    task = variation.build_combination_task(conn)
    # must NOT pick the (h1,h2) over-threshold pair
    assert set(task["factor_ids"]) != {"h1", "h2"}
    assert task["correlation"] < variation.CORR_MAX
