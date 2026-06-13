"""Learn module — lessons store/decay/retrieval (E10) — RED-first per CLAUDE.md.

Covers learn/lessons.py and the extract->store boundary in learn/analyst.py:

  (a) insert_lesson sets half_life_days FROM lesson_type (§6 decay table:
      30/60/120/180/365); an unknown type is REJECTED (no default 90).
  (b) temporal_score = exp(-ln2 * days_since(last_validated)/half_life_days)
      decays correctly (fresh ~ 1.0, one half-life ~ 0.5).
  (c) K=5 x 3-layer retrieval returns the right rows, ranked
      importance DESC, temporal_score DESC, capped at 5 per layer, keyed by
      the three layer names research/context.py imports.
  (d) populate_forbidden_directions writes a forbidden_directions row from a
      garbage outcome (and increments failure_count on repeat).
  (e) importance up/down-vote moves the score; purge removes lessons at <= 0.
  (f) record_outcome writes a strategy_outcomes row.
  (g) analyst.extract_lessons mocks at the SDK boundary (run_agent_session) and
      stores the returned candidate lessons — no real claude call.

All tests use temp DBs. firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import math
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def lessons():
    return importlib.import_module("learn.lessons")


@pytest.fixture
def analyst():
    return importlib.import_module("learn.analyst")


@pytest.fixture
def conn(tmp_path, monkeypatch, ledger_mod):
    """Fresh migrated temp DB (includes migration 10 tables)."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    c = ledger_mod._connect(db_path)
    yield c
    c.close()


def _iso(dt: datetime) -> str:
    return dt.replace(tzinfo=timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# (a) half_life derived from lesson_type; unknown rejected
# ---------------------------------------------------------------------------

EXPECTED_HALF_LIVES = {
    "structural_pattern": 180,
    "forbidden_region": 120,
    "implementation_hazard": 365,
    "regime_condition": 30,
    "execution_reality": 60,
    "meta_insight": 365,
    "alpha_lifecycle": 180,
}


@pytest.mark.parametrize("ltype,half_life", list(EXPECTED_HALF_LIVES.items()))
def test_half_life_derived_from_type(conn, lessons, ltype, half_life):
    lid = lessons.insert_lesson(
        conn,
        lesson_type=ltype,
        title="t",
        observation="o",
        hypothesis="h",
        prescription="p",
        conditions="{}",
        source_type="gauntlet_rejection",
        source_ids=["S1"],
    )
    row = conn.execute(
        "SELECT half_life_days, importance FROM lessons WHERE lesson_id = ?", (lid,)
    ).fetchone()
    assert row["half_life_days"] == half_life
    # default importance starts at 2.0 (no default 90 half-life anywhere)
    assert row["importance"] == pytest.approx(2.0)


def test_unknown_lesson_type_rejected_no_default_90(conn, lessons):
    with pytest.raises((ValueError, KeyError)):
        lessons.insert_lesson(
            conn,
            lesson_type="totally_made_up_type",
            title="t",
            observation="o",
            hypothesis="h",
            prescription="p",
            conditions="{}",
            source_type="gauntlet_rejection",
            source_ids=["S1"],
        )
    # and nothing was written with a default 90
    cnt = conn.execute(
        "SELECT COUNT(*) FROM lessons WHERE half_life_days = 90"
    ).fetchone()[0]
    assert cnt == 0


def test_live_outcome_importance_starts_at_5(conn, lessons):
    lid = lessons.insert_lesson(
        conn,
        lesson_type="alpha_lifecycle",
        title="t",
        observation="o",
        hypothesis="h",
        prescription="p",
        conditions="{}",
        source_type="live_failure",
        source_ids=["S1"],
        importance=5.0,
    )
    row = conn.execute(
        "SELECT importance FROM lessons WHERE lesson_id = ?", (lid,)
    ).fetchone()
    assert row["importance"] == pytest.approx(5.0)


# ---------------------------------------------------------------------------
# (b) temporal_score decay
# ---------------------------------------------------------------------------

def test_temporal_score_fresh_is_one(conn, lessons):
    now = datetime(2026, 6, 13)
    score = lessons.temporal_score(
        half_life_days=60, last_validated=_iso(now), now=now
    )
    assert score == pytest.approx(1.0, abs=1e-9)


def test_temporal_score_one_half_life_is_half(conn, lessons):
    now = datetime(2026, 6, 13)
    validated = now - timedelta(days=60)
    score = lessons.temporal_score(
        half_life_days=60, last_validated=_iso(validated), now=now
    )
    assert score == pytest.approx(0.5, abs=1e-6)


def test_temporal_score_two_half_lives_is_quarter(conn, lessons):
    now = datetime(2026, 6, 13)
    validated = now - timedelta(days=360)
    score = lessons.temporal_score(
        half_life_days=180, last_validated=_iso(validated), now=now
    )
    assert score == pytest.approx(0.25, abs=1e-6)


def test_temporal_score_matches_closed_form(conn, lessons):
    now = datetime(2026, 6, 13)
    validated = now - timedelta(days=37)
    score = lessons.temporal_score(
        half_life_days=120, last_validated=_iso(validated), now=now
    )
    expected = math.exp(-math.log(2) * 37 / 120)
    assert score == pytest.approx(expected, abs=1e-9)


# ---------------------------------------------------------------------------
# (c) K=5 x 3-layer retrieval
# ---------------------------------------------------------------------------

def _seed(conn, lessons, ltype, title, importance, age_days):
    now = datetime(2026, 6, 13)
    lid = lessons.insert_lesson(
        conn,
        lesson_type=ltype,
        title=title,
        observation=f"obs {title}",
        hypothesis="h",
        prescription=f"presc {title}",
        conditions="{}",
        source_type="gauntlet_rejection",
        source_ids=["S1"],
        importance=importance,
        created_at=_iso(now - timedelta(days=age_days)),
        last_validated=_iso(now - timedelta(days=age_days)),
    )
    return lid


def test_retrieval_three_layers_keyed_for_context(conn, lessons):
    # §6 layer table: layer1 = structural_pattern/forbidden_region;
    # layer3-strategic = meta_insight/alpha_lifecycle; layer2-when/where =
    # regime_condition/execution_reality/implementation_hazard. The three
    # returned KEYS are the names research/context.py iterates over.
    _seed(conn, lessons, "structural_pattern", "A", 2.0, 0)   # layer 1
    _seed(conn, lessons, "meta_insight", "B", 2.0, 0)         # strategic layer
    _seed(conn, lessons, "regime_condition", "C", 2.0, 0)     # when/where layer

    out = lessons.get_lessons_for_prompt(conn)
    # keys must be exactly the three layer names research/context.py iterates over
    assert set(out.keys()) == {
        "structural_pattern",
        "implementation_hazard",
        "regime_condition",
    }
    titles = {layer: [l["title"] for l in rows] for layer, rows in out.items()}
    assert "A" in titles["structural_pattern"]   # build/avoid layer
    assert "B" in titles["implementation_hazard"]  # strategic-guidance layer key
    assert "C" in titles["regime_condition"]     # when/where layer


def test_retrieval_layer_groups_multiple_types(conn, lessons):
    # forbidden_region belongs with structural_pattern (layer 1)
    _seed(conn, lessons, "structural_pattern", "SP", 2.0, 0)
    _seed(conn, lessons, "forbidden_region", "FR", 2.0, 0)
    # execution_reality belongs with regime_condition (layer 2)
    _seed(conn, lessons, "execution_reality", "ER", 2.0, 0)
    _seed(conn, lessons, "regime_condition", "RC", 2.0, 0)
    # meta_insight / alpha_lifecycle belong with implementation_hazard? No —
    # layer 3 is its own. The three returned layers carry these by §6 table.
    out = lessons.get_lessons_for_prompt(conn)
    all_titles = {l["title"] for rows in out.values() for l in rows}
    assert {"SP", "FR", "ER", "RC"} <= all_titles


def test_retrieval_caps_at_5_per_layer(conn, lessons):
    for i in range(8):
        _seed(conn, lessons, "structural_pattern", f"S{i}", 2.0 + i, 0)
    out = lessons.get_lessons_for_prompt(conn)
    assert len(out["structural_pattern"]) == 5


def test_retrieval_ranks_importance_then_decay(conn, lessons):
    # higher importance ranks first regardless of age
    _seed(conn, lessons, "structural_pattern", "LOW_FRESH", 1.0, 0)
    _seed(conn, lessons, "structural_pattern", "HIGH_OLD", 9.0, 100)
    # tie on importance -> fresher (higher temporal_score) ranks first
    _seed(conn, lessons, "structural_pattern", "TIE_OLD", 5.0, 90)
    _seed(conn, lessons, "structural_pattern", "TIE_FRESH", 5.0, 1)

    rows = lessons.get_lessons_for_prompt(conn)["structural_pattern"]
    titles = [r["title"] for r in rows]
    assert titles[0] == "HIGH_OLD"  # importance dominates
    # among the 5.0 ties, the fresher one precedes the older one
    assert titles.index("TIE_FRESH") < titles.index("TIE_OLD")
    # the lowest-importance one is last
    assert titles[-1] == "LOW_FRESH"


def test_retrieval_rows_have_context_fields(conn, lessons):
    _seed(conn, lessons, "structural_pattern", "A", 2.0, 0)
    rows = lessons.get_lessons_for_prompt(conn)["structural_pattern"]
    r = rows[0]
    # research/context.py reads these keys
    for key in ("lesson_id", "confidence", "evidence_count", "observation",
                "prescription"):
        assert key in r


# ---------------------------------------------------------------------------
# (d) forbidden_directions from garbage outcome
# ---------------------------------------------------------------------------

def test_populate_forbidden_directions_from_garbage(conn, lessons):
    outcome = {
        "strategy_id": "S_garb",
        "classification": "garbage",
        "theme": "funding_mean_reversion",
        "market": "SOL-PERP",
        "keywords": ["funding", "mean_reversion", "z-score"],
        "reason": "no edge after costs; mandatory 1/5",
    }
    lessons.populate_forbidden_directions(conn, outcome)
    rows = conn.execute(
        "SELECT description, reason, failure_count, status FROM forbidden_directions"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["failure_count"] == 1
    assert rows[0]["status"] == "active"
    assert "funding" in rows[0]["description"].lower()


def test_forbidden_directions_increments_on_repeat(conn, lessons):
    outcome = {
        "strategy_id": "S1",
        "classification": "garbage",
        "theme": "funding_mean_reversion",
        "market": "SOL-PERP",
        "keywords": ["funding", "mean_reversion"],
        "reason": "no edge",
    }
    lessons.populate_forbidden_directions(conn, outcome)
    outcome2 = dict(outcome, strategy_id="S2")
    lessons.populate_forbidden_directions(conn, outcome2)
    rows = conn.execute(
        "SELECT failure_count FROM forbidden_directions"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["failure_count"] == 2


def test_forbidden_directions_skips_non_garbage(conn, lessons):
    outcome = {
        "strategy_id": "S_near",
        "classification": "near_miss",
        "theme": "momentum",
        "market": "BTC-PERP",
        "keywords": ["momentum"],
        "reason": "near miss on cost",
    }
    lessons.populate_forbidden_directions(conn, outcome)
    cnt = conn.execute("SELECT COUNT(*) FROM forbidden_directions").fetchone()[0]
    assert cnt == 0


# ---------------------------------------------------------------------------
# (e) importance up/down-vote + purge
# ---------------------------------------------------------------------------

def test_upvote_increments_importance(conn, lessons):
    lid = _seed(conn, lessons, "structural_pattern", "A", 2.0, 0)
    lessons.adjust_importance(conn, lid, +1.0)
    row = conn.execute(
        "SELECT importance, evidence_count FROM lessons WHERE lesson_id = ?", (lid,)
    ).fetchone()
    assert row["importance"] == pytest.approx(3.0)


def test_downvote_decrements_importance(conn, lessons):
    lid = _seed(conn, lessons, "structural_pattern", "A", 2.0, 0)
    lessons.adjust_importance(conn, lid, -1.0)
    row = conn.execute(
        "SELECT importance FROM lessons WHERE lesson_id = ?", (lid,)
    ).fetchone()
    assert row["importance"] == pytest.approx(1.0)


def test_purge_removes_nonpositive_importance(conn, lessons):
    keep = _seed(conn, lessons, "structural_pattern", "KEEP", 2.0, 0)
    drop = _seed(conn, lessons, "structural_pattern", "DROP", 1.0, 0)
    # drive DROP to <= 0
    lessons.adjust_importance(conn, drop, -1.0)
    purged = lessons.purge_dead_lessons(conn)
    assert purged == 1
    remaining = {
        r["lesson_id"]
        for r in conn.execute("SELECT lesson_id FROM lessons").fetchall()
    }
    assert keep in remaining
    assert drop not in remaining


def test_downvote_to_zero_then_purged_not_in_retrieval(conn, lessons):
    lid = _seed(conn, lessons, "structural_pattern", "GONE", 1.0, 0)
    lessons.adjust_importance(conn, lid, -1.0)
    lessons.purge_dead_lessons(conn)
    out = lessons.get_lessons_for_prompt(conn)
    titles = {l["title"] for rows in out.values() for l in rows}
    assert "GONE" not in titles


# ---------------------------------------------------------------------------
# (f) record_outcome
# ---------------------------------------------------------------------------

def test_record_outcome_writes_strategy_outcomes_row(conn, lessons):
    oid = lessons.record_outcome(
        conn,
        strategy_id="S1",
        outcome_stage="gauntlet_rejected",
        hypothesis="momentum persists",
        strategy_family="momentum",
        metrics={"oos_sharpe": 0.2},
        failure_reasons=["cost_sensitivity"],
        market_regime={"vol_percentile": 0.6},
    )
    row = conn.execute(
        "SELECT * FROM strategy_outcomes WHERE outcome_id = ?", (oid,)
    ).fetchone()
    assert row is not None
    assert row["strategy_id"] == "S1"
    assert row["outcome_stage"] == "gauntlet_rejected"
    assert row["strategy_family"] == "momentum"
    # JSON-encoded metrics round-trip
    import json
    assert json.loads(row["metrics"])["oos_sharpe"] == 0.2
    assert json.loads(row["failure_reasons"]) == ["cost_sensitivity"]


# ---------------------------------------------------------------------------
# (g) analyst.extract_lessons — SDK boundary mocked, no real claude call
# ---------------------------------------------------------------------------

def test_extract_lessons_mocks_sdk_and_stores(conn, analyst, lessons):
    outcome = {
        "strategy_id": "S1",
        "outcome_type": "gauntlet_rejection",
        "classification": "weak",
        "code": "def signal(df): return df['close']",
        "hypothesis": "price levels mean-revert",
        "failure_detail": "stationarity test failed, ADF p=0.4",
        "strategy_family": "mean_reversion",
    }
    fake = mock.Mock()
    fake.is_error = False
    fake.cost_usd = 0.0
    fake.structured_output = {
        "lessons": [
            {
                "lesson_type": "implementation_hazard",
                "title": "z-score on price levels fails ADF",
                "observation": "ADF p=0.4 on close-price z-score",
                "hypothesis": "price levels non-stationary",
                "prescription": "use returns, not price levels",
                "conditions": "any mean-reversion on perp prices",
                "failure_margin": "total",
                "causal_check": "rejected small-sample alt",
                "importance": 2.0,
            }
        ],
        "forbidden_directions": [],
    }
    with mock.patch.object(analyst, "run_agent_session", return_value=fake) as m:
        candidates = analyst.extract_lessons(conn, outcome)
    # the only LLM path is run_agent_session (no raw anthropic)
    assert m.called
    assert len(candidates["lessons"]) == 1
    # stored into lessons with the derived half-life (365 for implementation_hazard)
    row = conn.execute(
        "SELECT half_life_days, lesson_type FROM lessons"
    ).fetchone()
    assert row is not None
    assert row["lesson_type"] == "implementation_hazard"
    assert row["half_life_days"] == 365


def test_extract_lessons_garbage_seeds_forbidden_direction(conn, analyst):
    outcome = {
        "strategy_id": "Sg",
        "outcome_type": "gauntlet_rejection",
        "classification": "garbage",
        "code": "x",
        "hypothesis": "funding mean reversion",
        "failure_detail": "mandatory 1/5",
        "strategy_family": "funding",
        "theme": "funding_mean_reversion",
        "market": "SOL-PERP",
        "keywords": ["funding", "mean_reversion"],
    }
    fake = mock.Mock()
    fake.is_error = False
    fake.cost_usd = 0.0
    fake.structured_output = {
        "lessons": [],
        "forbidden_directions": [
            {
                "theme": "funding_mean_reversion",
                "market": "SOL-PERP",
                "keywords": ["funding", "mean_reversion"],
                "reason": "no edge after costs",
            }
        ],
    }
    with mock.patch.object(analyst, "run_agent_session", return_value=fake):
        analyst.extract_lessons(conn, outcome)
    cnt = conn.execute("SELECT COUNT(*) FROM forbidden_directions").fetchone()[0]
    assert cnt == 1


def test_extract_lessons_records_outcome(conn, analyst):
    outcome = {
        "strategy_id": "S_rec",
        "outcome_type": "gauntlet_rejection",
        "classification": "weak",
        "code": "x",
        "hypothesis": "h",
        "failure_detail": "d",
        "strategy_family": "momentum",
    }
    fake = mock.Mock()
    fake.is_error = False
    fake.cost_usd = 0.0
    fake.structured_output = {"lessons": [], "forbidden_directions": []}
    with mock.patch.object(analyst, "run_agent_session", return_value=fake):
        analyst.extract_lessons(conn, outcome)
    row = conn.execute(
        "SELECT strategy_id, outcome_stage FROM strategy_outcomes WHERE strategy_id = ?",
        ("S_rec",),
    ).fetchone()
    assert row is not None


if __name__ == "__main__":
    import sys
    sys.exit(pytest.main([__file__, "-v"]))
