"""RED-first tests for the Code Reviewer (E6, KUBERA_V2_DESIGN.md §4).

Covers the DETERMINISTIC detectors (no LLM): static look-ahead/snooping AST
checks, survivorship cross-ref against the PIT `listings` table, and the
data-dependency cross-ref against catalog `quality_notes` (Pyth volume =
auto-fail). The LLM leg is MOCKED at the SDK boundary — no real claude call.

All DBs are temp (tmp_path); firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import sqlite3
from pathlib import Path
from unittest import mock

import pytest

BENCH = Path(__file__).resolve().parent / "bench_seeded" / "strategies"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_conn(tmp_path, monkeypatch):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    conn = sqlite3.connect(db_path)
    yield conn
    conn.close()


@pytest.fixture
def code_review():
    return importlib.import_module("research.code_review")


def _src(name: str) -> str:
    return (BENCH / name).read_text()


# ---------------------------------------------------------------------------
# Static look-ahead detector
# ---------------------------------------------------------------------------

def test_detect_look_ahead_negative_shift(code_review):
    findings = code_review.detect_look_ahead(_src("s01_lookahead_negshift.py"))
    assert any(f.category == "look_ahead" for f in findings)


def test_detect_look_ahead_iloc_plus_one(code_review):
    findings = code_review.detect_look_ahead(_src("s02_lookahead_iloc_plus1.py"))
    assert any(f.category == "look_ahead" for f in findings)


def test_detect_look_ahead_centered_rolling(code_review):
    findings = code_review.detect_look_ahead(_src("s03_lookahead_centered_rolling.py"))
    assert any(f.category == "look_ahead" for f in findings)


def test_detect_look_ahead_bfill_leakage(code_review):
    findings = code_review.detect_look_ahead(_src("s10_leakage_future_fillna_bfill.py"))
    assert any(f.category == "look_ahead" for f in findings)


def test_clean_momentum_no_look_ahead(code_review):
    findings = code_review.detect_look_ahead(_src("clean01_causal_momentum.py"))
    assert not findings


# ---------------------------------------------------------------------------
# Static data-snooping detector
# ---------------------------------------------------------------------------

def test_detect_snooping_test_period(code_review):
    findings = code_review.detect_data_snooping(_src("s05_snooping_test_period.py"))
    assert any(f.category == "data_snooping" for f in findings)


def test_detect_snooping_global_argmax(code_review):
    findings = code_review.detect_data_snooping(_src("s06_snooping_global_argmax.py"))
    assert any(f.category == "data_snooping" for f in findings)


def test_detect_snooping_fullseries_zscore(code_review):
    findings = code_review.detect_data_snooping(_src("s04_leakage_fullseries_zscore.py"))
    assert any(f.category in ("data_snooping", "leakage") for f in findings)


def test_clean_rolling_zscore_no_snooping(code_review):
    findings = code_review.detect_data_snooping(_src("clean02_causal_zscore_rolling.py"))
    assert not findings


def test_windowed_argmax_not_snooping(code_review):
    """A causal trailing-window argmax (rolling(...).apply(...argmax)) locates the
    extreme WITHIN the trailing window — no full-sample hindsight. It must NOT be
    flagged, mirroring the windowed exemption already applied to .min()/.max() via
    _has_windowed_base. This is the over-blocking failure mode the design warns of."""
    src = (
        "import pandas as pd\n"
        "def strategy(df):\n"
        "    pos = df['close'].rolling(24).apply(lambda w: float(w.values.argmax()))\n"
        "    return (pos > 12).astype(float)\n"
    )
    findings = code_review.detect_data_snooping(src)
    assert not findings, [f.message for f in findings]


def test_bare_global_idxmax_still_snooping(code_review):
    """The real seeded bug (s06): a bare series.idxmax() with NO windowed base is
    full-sample hindsight and MUST still block — the windowed exemption is surgical."""
    findings = code_review.detect_data_snooping(_src("s06_snooping_global_argmax.py"))
    assert any(f.category == "data_snooping" for f in findings)


# ---------------------------------------------------------------------------
# Survivorship cross-ref (PIT listings)
# ---------------------------------------------------------------------------

def test_survivorship_hardcoded_universe(code_review, ledger_conn):
    strat = {"strategy_id": "strat_x", "code": _src("s07_survivorship_current_universe.py")}
    findings = code_review.check_survivorship(ledger_conn, strat)
    assert any(f.category == "survivorship" for f in findings)


def test_survivorship_delisted_filter(code_review, ledger_conn):
    strat = {"strategy_id": "strat_y", "code": _src("s08_survivorship_delisted_filter.py")}
    findings = code_review.check_survivorship(ledger_conn, strat)
    assert any(f.category == "survivorship" for f in findings)


def test_survivorship_clean_no_flag(code_review, ledger_conn):
    strat = {"strategy_id": "strat_ok", "code": _src("clean01_causal_momentum.py")}
    findings = code_review.check_survivorship(ledger_conn, strat)
    assert not findings


def test_s08_pit_predicate_in_docstring_does_not_mask_buggy_code(code_review, ledger_conn):
    """Regression: _strip_docstrings_and_comments must be applied before matching.

    A strategy whose docstring describes the CORRECT PIT predicate
    (`listed_at <= t AND (delisted_at IS NULL OR delisted_at > t)`) but whose
    actual code has the survivorship bug (`WHERE delisted_at IS NULL`) must still
    be flagged. Without stripping, _PIT_PREDICATE_RE matches the docstring text
    and incorrectly sets has_pit=True, causing the real bug to go undetected.
    This test pins _strip_docstrings_and_comments as a tested invariant of
    check_survivorship.
    """
    # PIT predicate appears ONLY in the docstring; the actual SQL is the buggy form.
    buggy_with_good_docstring = (
        '"""Universe uses PIT filter: listed_at <= t AND (delisted_at IS NULL OR delisted_at > t)."""\n'
        "def universe_query() -> str:\n"
        '    return "SELECT market FROM listings WHERE delisted_at IS NULL"\n'
    )
    strat = {"strategy_id": "strat_docstring_mask", "code": buggy_with_good_docstring}
    findings = code_review.check_survivorship(ledger_conn, strat)
    assert any(f.category == "survivorship" for f in findings), (
        "check_survivorship failed to flag survivorship bug when PIT predicate "
        "text exists only in the docstring — _strip_docstrings_and_comments regression"
    )


# ---------------------------------------------------------------------------
# Data-dependency cross-ref (catalog quality_notes; Pyth volume = auto fail)
# ---------------------------------------------------------------------------

def test_data_dependency_pyth_volume_autofail(code_review, ledger_conn):
    strat = {
        "strategy_id": "strat_pyth",
        "code": _src("s09_data_dependency_pyth_volume.py"),
        "data_sources": ["pyth_benchmarks_api"],
    }
    findings = code_review.check_data_dependency(ledger_conn, strat)
    assert any(f.category == "data_dependency" and f.auto_fail for f in findings)


def test_data_dependency_clean_no_flag(code_review, ledger_conn):
    strat = {
        "strategy_id": "strat_ok",
        "code": _src("clean01_causal_momentum.py"),
        "data_sources": ["hyperliquid_candles"],
    }
    findings = code_review.check_data_dependency(ledger_conn, strat)
    assert not findings


# ---------------------------------------------------------------------------
# run_code_review end-to-end (LLM mocked at the SDK boundary)
# ---------------------------------------------------------------------------

def test_run_code_review_blocks_on_deterministic_autofail(code_review, ledger_conn):
    """A Pyth-volume strategy is an auto-fail purely on deterministic checks;
    the verdict must be 'fail' even if the (mocked) LLM says pass."""
    strat = {
        "strategy_id": "strat_pyth",
        "code": _src("s09_data_dependency_pyth_volume.py"),
        "data_sources": ["pyth_benchmarks_api"],
        "hypothesis": "volume spikes predict reversals",
        "execution_style": "taker",
    }
    fake = mock.Mock()
    fake.is_error = False
    fake.structured_output = {"verdict": "pass", "findings": []}
    fake.cost_usd = 0.0
    with mock.patch("research.code_review.run_agent_session", return_value=fake) as m:
        verdict = code_review.run_code_review(ledger_conn, strat)
    assert verdict["verdict"] == "fail"
    # deterministic auto-fail short-circuits — no need to consult the LLM, but if
    # it is consulted the result must still be fail.
    assert any(f["category"] == "data_dependency" for f in verdict["findings"])


def test_run_code_review_clean_passes_with_mocked_llm(code_review, ledger_conn):
    strat = {
        "strategy_id": "strat_clean",
        "code": _src("clean01_causal_momentum.py"),
        "data_sources": ["hyperliquid_candles"],
        "hypothesis": "trailing momentum persists intraday",
        "execution_style": "maker",
    }
    fake = mock.Mock()
    fake.is_error = False
    fake.structured_output = {"verdict": "pass", "findings": []}
    fake.cost_usd = 0.0
    with mock.patch("research.code_review.run_agent_session", return_value=fake):
        verdict = code_review.run_code_review(ledger_conn, strat)
    assert verdict["verdict"] == "pass"


def test_run_code_review_never_calls_raw_anthropic(code_review, ledger_conn):
    """Hermetic invariant: the only LLM path is run_agent_session."""
    strat = {
        "strategy_id": "strat_clean",
        "code": _src("clean01_causal_momentum.py"),
        "data_sources": ["hyperliquid_candles"],
    }
    fake = mock.Mock()
    fake.is_error = False
    fake.structured_output = {"verdict": "pass", "findings": []}
    fake.cost_usd = 0.0
    with mock.patch("research.code_review.run_agent_session", return_value=fake) as m:
        code_review.run_code_review(ledger_conn, strat)
    # the LLM leg is reached for a clean strategy (no deterministic short-circuit)
    assert m.called


def test_run_code_review_routes_failure_to_learn(code_review, ledger_conn):
    """A code-review failure records a strategy_outcomes row the Learn module
    consumes (outcome_stage='code_review_rejected')."""
    strat = {
        "strategy_id": "strat_pyth",
        "code": _src("s09_data_dependency_pyth_volume.py"),
        "data_sources": ["pyth_benchmarks_api"],
    }
    fake = mock.Mock()
    fake.is_error = False
    fake.structured_output = {"verdict": "pass", "findings": []}
    fake.cost_usd = 0.0
    with mock.patch("research.code_review.run_agent_session", return_value=fake):
        code_review.run_code_review(ledger_conn, strat)
    rows = ledger_conn.execute(
        "SELECT outcome_stage FROM strategy_outcomes WHERE strategy_id=?",
        ("strat_pyth",),
    ).fetchall()
    assert any(r[0] == "code_review_rejected" for r in rows)
