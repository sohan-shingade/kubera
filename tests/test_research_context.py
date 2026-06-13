"""Dynamic research-context assembly — RED-first tests per CLAUDE.md bug loop.

Covers exit box E2 (KUBERA_V2_DESIGN.md §3 Prompt Architecture / How Lessons
Reach the Researcher / Market Awareness Block / Capacity-Aware / Mode-Specific
Prompt Sections; §3b Fix 3 build_calibration_context).

  research/calibration.py build_calibration_context(conn) -> str
    - pure table-driven from gauntlet_results (last 30d): the three §3b Fix 3
      SQL queries (recent classification counts, failure-mode sums, top
      near-misses). No hardcoded numbers.

  research/context.py build_dynamic_context(conn, mode, source_strategy_id,
      factor_ids) -> str
    - assembles {mode_section}, {gauntlet_calibration}, {formatted_lessons},
      {formatted_forbidden}, {factor_registry_summary},
      {market_awareness_block}, {capital_constraints} for new/variation/
      combination modes. Placeholder names match prompts/researcher_v2.md.

All tests use temp DBs (migrations applied). firm/ledger.db is NEVER touched.
LLM/lesson-retrieval is mocked at the documented boundary — no real claude call.
"""
from __future__ import annotations

import importlib
import sqlite3

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def conn(tmp_path, monkeypatch, ledger_mod):
    """Fresh temp ledger (full migrations) + gauntlet threshold rows seeded."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    # gauntlet thresholds live in risk_limits (data, not constants).
    gates = importlib.import_module("gauntlet.gates")
    gates.ensure_gauntlet_threshold_rows(c)
    yield c
    c.close()


def _seed_gauntlet(c: sqlite3.Connection) -> None:
    """Seed gauntlet_results: 2 pass, 3 near_miss, 5 garbage (all within 30d).

    Failure flags chosen so cost sensitivity is the dominant failure mode and
    regime second, matching the §3b Fix 3 narrative.
    """
    rows = []
    now = "datetime('now')"
    # passes
    for i in range(2):
        rows.append((f"S_pass_{i}", 1.05, 1, 1.0, 5, 2, 1, "none", 0.30, "pass"))
    # near-misses (overall fail, mandatory miss on cost) with explicit margins
    nm = [
        ("S_nm_A", 0.85, 0, "cost_sensitivity", -0.05),
        ("S_nm_B", 0.92, 0, "regime_robustness", -0.08),
        ("S_nm_C", 0.81, 0, "cost_sensitivity", -0.12),
    ]
    for sid, sharpe, cost_pass, miss, margin in nm:
        c.execute(
            """INSERT INTO gauntlet_results
               (strategy_id, run_id, oos_sharpe, oos_sharpe_pass,
                cost_sens_pass, regime_pass, stationarity_pass,
                mandatory_passed, quality_passed, tests_passed, overall_pass,
                nearest_miss, nearest_margin, classification, created_at)
               VALUES (?, 'r1', ?, 1, ?, ?, 1, 4, 2, 6, 0, ?, ?, 'near_miss',
                       datetime('now'))""",
            (
                sid,
                sharpe,
                cost_pass,
                1 if miss != "regime_robustness" else 0,
                miss,
                margin,
            ),
        )
    # garbage (overall fail, cost+regime fails dominate)
    for i in range(5):
        c.execute(
            """INSERT INTO gauntlet_results
               (strategy_id, run_id, oos_sharpe, oos_sharpe_pass,
                cost_sens_pass, regime_pass, stationarity_pass,
                mandatory_passed, quality_passed, tests_passed, overall_pass,
                nearest_miss, nearest_margin, classification, created_at)
               VALUES (?, 'r1', ?, 0, 0, ?, 1, 2, 1, 3, 0,
                       'oos_sharpe', ?, 'garbage', datetime('now'))""",
            (f"S_garb_{i}", 0.1 + i * 0.01, 0 if i < 3 else 1, -0.7 + i * 0.01),
        )
    # passes need real rows
    for sid, sharpe, mc, mc_pass, mp, qp, op, miss, margin, cls in rows:
        c.execute(
            """INSERT INTO gauntlet_results
               (strategy_id, run_id, oos_sharpe, oos_sharpe_pass,
                cost_sens_pass, regime_pass, stationarity_pass,
                mandatory_passed, quality_passed, tests_passed, overall_pass,
                nearest_miss, nearest_margin, classification, created_at)
               VALUES (?, 'r1', ?, 1, 1, 1, 1, ?, ?, ?, ?, ?, ?, ?,
                       datetime('now'))""",
            (sid, sharpe, mp, qp, op, op, miss, margin, cls),
        )
    # one STALE garbage outside the 30d window — must be EXCLUDED.
    c.execute(
        """INSERT INTO gauntlet_results
           (strategy_id, run_id, oos_sharpe, oos_sharpe_pass, cost_sens_pass,
            regime_pass, stationarity_pass, mandatory_passed, quality_passed,
            tests_passed, overall_pass, nearest_miss, nearest_margin,
            classification, created_at)
           VALUES ('S_stale', 'r1', 0.05, 0, 0, 0, 0, 0, 0, 0, 0,
                   'oos_sharpe', -0.9, 'garbage', datetime('now', '-60 days'))""",
    )
    c.commit()


def _seed_forbidden(c: sqlite3.Connection) -> None:
    c.executemany(
        """INSERT INTO forbidden_directions
           (direction_id, description, reason, failure_count, last_attempt,
            status)
           VALUES (?, ?, ?, ?, datetime('now'), 'active')""",
        [
            ("FD_top", "pure 1m momentum on altcoins", "killed by cost drag", 9),
            ("FD_mid", "raw funding without basis", "noise", 4),
            ("FD_inactive", "retired idea", "resolved", 7),
        ],
    )
    # mark one inactive so it is filtered out of the top list
    c.execute("UPDATE forbidden_directions SET status='retired' "
              "WHERE direction_id='FD_inactive'")
    c.commit()


def _seed_factors(c: sqlite3.Connection) -> None:
    c.executemany(
        """INSERT INTO factor_registry
           (factor_id, name, category, status, ic_oos, sharpe_oos, created_at)
           VALUES (?, ?, ?, 'active', ?, ?, datetime('now'))""",
        [
            ("F_fund", "funding_zscore_basis", "funding", 0.04, 1.1),
            ("F_mom", "weekly_momentum", "momentum", 0.02, 0.9),
        ],
    )
    c.execute(
        "INSERT INTO factor_correlations (factor_a, factor_b, correlation, "
        "computed_at) VALUES ('F_fund', 'F_mom', 0.12, datetime('now'))"
    )
    c.commit()


# fake lesson retrieval matching the documented learn/lessons.py contract:
#   get_lessons_for_prompt(conn) -> dict[layer, list[dict]]
_FAKE_LESSONS = {
    "structural_pattern": [
        {
            "lesson_id": "LP-042",
            "confidence": "HIGH",
            "evidence_count": 12,
            "observation": "Funding z-score with basis adjustment passes 3x more.",
            "prescription": "Always adjust for basis before funding signals.",
        }
    ],
    "implementation_hazard": [
        {
            "lesson_id": "LP-087",
            "confidence": "HIGH",
            "evidence_count": 8,
            "observation": "np.mean(closes) fails stationarity.",
            "prescription": "Use returns, not price levels, for z-score.",
        }
    ],
    "regime_condition": [
        {
            "lesson_id": "LP-103",
            "confidence": "MEDIUM",
            "evidence_count": 4,
            "observation": "Momentum negative Sharpe when vol_percentile>0.75.",
            "prescription": "In high-vol regime avoid pure momentum.",
        }
    ],
}


# ---------------------------------------------------------------------------
# calibration.py
# ---------------------------------------------------------------------------

def test_calibration_reflects_seeded_counts_and_nearmiss(conn):
    _seed_gauntlet(conn)
    cal = importlib.import_module("research.calibration")
    txt = cal.build_calibration_context(conn)

    # classification counts (2 pass / 3 near_miss / 5 garbage = 10 in 30d)
    assert "2" in txt and "3" in txt and "5" in txt
    assert "near_miss" in txt.lower() or "near-miss" in txt.lower()

    # dominant failure mode is cost sensitivity; regime second.
    low = txt.lower()
    assert "cost" in low
    assert low.index("cost") < low.index("regime")

    # top near-miss ids by margin must appear (ordered by nearest_margin DESC:
    # -0.05 > -0.08 > -0.12 -> S_nm_A first).
    assert "S_nm_A" in txt and "S_nm_B" in txt and "S_nm_C" in txt
    assert txt.index("S_nm_A") < txt.index("S_nm_C")

    # stale (>30d) garbage row must NOT leak into the window.
    assert "S_stale" not in txt


def test_calibration_thresholds_are_table_driven(conn):
    _seed_gauntlet(conn)
    cal = importlib.import_module("research.calibration")
    txt = cal.build_calibration_context(conn)
    # OOS Sharpe threshold 0.8 comes from risk_limits, not a constant.
    assert "0.8" in txt
    # prove table-driven: bump the row and the rendered threshold follows.
    conn.execute(
        "UPDATE risk_limits SET threshold=0.95 "
        "WHERE limit_id='gauntlet_oos_sharpe_min'"
    )
    conn.commit()
    txt2 = cal.build_calibration_context(conn)
    assert "0.95" in txt2


def test_calibration_empty_window_does_not_crash(conn):
    # no gauntlet rows at all
    cal = importlib.import_module("research.calibration")
    txt = cal.build_calibration_context(conn)
    assert isinstance(txt, str) and txt.strip()


# ---------------------------------------------------------------------------
# context.py — placeholders filled for each mode
# ---------------------------------------------------------------------------

_PLACEHOLDERS = [
    "{mode_section}",
    "{gauntlet_calibration}",
    "{formatted_lessons}",
    "{formatted_forbidden}",
    "{factor_registry_summary}",
    "{market_awareness_block}",
    "{capital_constraints}",
]


@pytest.fixture
def patched_lessons(monkeypatch):
    ctx = importlib.import_module("research.context")
    monkeypatch.setattr(
        ctx, "get_lessons_for_prompt", lambda conn: _FAKE_LESSONS, raising=False
    )
    return ctx


def _seed_all(c):
    _seed_gauntlet(c)
    _seed_forbidden(c)
    _seed_factors(c)


@pytest.mark.parametrize("mode", ["new", "variation", "combination"])
def test_all_placeholders_filled_each_mode(conn, patched_lessons, mode):
    _seed_all(conn)
    ctx = patched_lessons
    kwargs = {}
    if mode == "variation":
        kwargs["source_strategy_id"] = "S_nm_A"
    if mode == "combination":
        kwargs["factor_ids"] = ["F_fund", "F_mom"]
    out = ctx.build_dynamic_context(conn, mode, **kwargs)
    assert isinstance(out, str) and out.strip()
    # no raw template placeholder may survive unfilled.
    for ph in _PLACEHOLDERS:
        assert ph not in out, f"unfilled placeholder {ph} in mode={mode}"


def test_new_mode_includes_calibration_lessons_forbidden(conn, patched_lessons):
    _seed_all(conn)
    out = patched_lessons.build_dynamic_context(conn, "new")
    # calibration data present
    assert "S_nm_A" in out
    # lesson prescriptions reach the prompt
    assert "LP-042" in out
    assert "adjust for basis" in out
    # top forbidden (by failure_count) present; retired one excluded
    assert "pure 1m momentum" in out
    assert "retired idea" not in out
    # factor registry summary present
    assert "funding_zscore_basis" in out
    # capital constraints + market awareness block present
    assert "min_capital_usd" in out or "min order" in out.lower()
    low = out.lower()
    assert "regime" in low and ("fear" in low or "greed" in low)


def test_variation_mode_pulls_source_gauntlet(conn, patched_lessons):
    _seed_all(conn)
    out = patched_lessons.build_dynamic_context(
        conn, "variation", source_strategy_id="S_nm_A"
    )
    # source strategy id + its failed test (cost_sensitivity) + margin surface.
    assert "S_nm_A" in out
    assert "cost_sensitivity" in out
    assert "-0.05" in out


def test_combination_mode_includes_corr_matrix(conn, patched_lessons):
    _seed_all(conn)
    out = patched_lessons.build_dynamic_context(
        conn, "combination", factor_ids=["F_fund", "F_mom"]
    )
    assert "F_fund" in out and "F_mom" in out
    # pairwise correlation (0.12, below 0.3) surfaces for the combination task.
    assert "0.12" in out


def test_market_awareness_neutral_default_labeled(conn, patched_lessons):
    # No regime/sentiment source exists in the schema -> must render a clearly
    # labeled neutral default rather than fabricate numbers.
    _seed_all(conn)
    out = patched_lessons.build_dynamic_context(conn, "new")
    low = out.lower()
    assert "neutral" in low or "unavailable" in low or "no live" in low
