"""Phase 2 prompt-artifact tests (E1, E6, E10).

These three prompts are git-tracked artifacts (no pytest in the prompt itself).
This module asserts the artifacts exist, are non-trivial, and that
researcher_v2.md exposes EXACTLY the {placeholder} markers that
research/context.py (E2) relies on to inject dynamic context.

RED-first: written before the prompts existed; assert-then-create.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PROMPTS = REPO / "prompts"

RESEARCHER = PROMPTS / "researcher_v2.md"
CODE_REVIEWER = PROMPTS / "code_reviewer_v1.md"
ANALYST = PROMPTS / "analyst_v1.md"

# These names are the contract with research/context.py.build_dynamic_context.
# If you rename one here you MUST rename it in the context assembler.
REQUIRED_PLACEHOLDERS = [
    "{mode_section}",
    "{gauntlet_calibration}",
    "{formatted_lessons}",
    "{formatted_forbidden}",
    "{factor_registry_summary}",
    "{market_awareness_block}",
    "{capital_constraints}",
]


def _read(p: Path) -> str:
    assert p.exists(), f"missing prompt artifact: {p}"
    return p.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Existence + non-triviality
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [RESEARCHER, CODE_REVIEWER, ANALYST])
def test_prompt_exists(path: Path) -> None:
    assert path.exists(), f"prompt artifact does not exist: {path}"


@pytest.mark.parametrize(
    "path,min_chars",
    [(RESEARCHER, 4000), (CODE_REVIEWER, 1500), (ANALYST, 1200)],
)
def test_prompt_non_trivial(path: Path, min_chars: int) -> None:
    text = _read(path)
    assert len(text) >= min_chars, (
        f"{path.name} is too short to be a real prompt ({len(text)} < {min_chars})"
    )


# ---------------------------------------------------------------------------
# researcher_v2.md — placeholder contract with context.py (E2)
# ---------------------------------------------------------------------------

def test_researcher_has_every_dynamic_placeholder() -> None:
    text = _read(RESEARCHER)
    for ph in REQUIRED_PLACEHOLDERS:
        assert ph in text, (
            f"researcher_v2.md is missing the dynamic-context placeholder {ph} "
            f"that research/context.py.build_dynamic_context fills"
        )


def test_researcher_placeholders_are_unambiguous() -> None:
    """No stray single-brace tokens that aren't one of the known placeholders.

    .format()-style assembly would crash on an unexpected {token}; this guards
    the static/dynamic seam so a typo can't silently break context injection.
    """
    text = _read(RESEARCHER)
    # find every {word} token (single brace, simple identifier)
    tokens = set(re.findall(r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_]*)\}(?!\})", text))
    allowed = {ph.strip("{}") for ph in REQUIRED_PLACEHOLDERS}
    stray = tokens - allowed
    assert not stray, (
        f"researcher_v2.md has unexpected {{placeholder}} tokens not in the "
        f"context.py contract: {sorted(stray)}"
    )


def test_researcher_documents_static_dynamic_split() -> None:
    text = _read(RESEARCHER).lower()
    assert "static" in text and "dynamic" in text, (
        "researcher_v2.md must document the static (system) / dynamic (per-call) split at the top"
    )


def test_researcher_keeps_v1_essentials() -> None:
    """v1 structure that §3 'What v1 Gets Right' says to keep."""
    text = _read(RESEARCHER)
    low = text.lower()
    # exact data inventory with row counts
    assert "21,576" in text or "21576" in text, "missing exact candle row counts from v1 inventory"
    assert "21,575" in text or "21575" in text, "missing exact funding row counts from v1 inventory"
    assert "273" in text, "missing OKX 273-row inventory figure"
    # read flint docs first
    assert "flint" in low and "docs" in low, "missing 'read flint docs first' directive"
    # pre-registration
    assert "pre-regist" in low, "missing hypothesis pre-registration discipline"
    # bridge self-check
    assert "bridge" in low, "missing bridge self-check"
    # hard rotation rules
    assert "rotation" in low, "missing hard rotation rules"
    # non-negotiables
    assert "non-negotiable" in low, "missing non-negotiables section"
    # when NOT to submit
    assert "when not to submit" in low, "missing 'when NOT to submit' section"
    # real failure example (the canonical 1.4 -> -0.05 calibration story)
    assert "1.4" in text and "-0.05" in text, "missing the real failure example (claimed 1.4, bridge -0.05)"


def test_researcher_adapted_for_typed_tool() -> None:
    """v2 calls the submit_strategy typed tool, NOT raw sqlite3/CLI."""
    text = _read(RESEARCHER)
    assert "submit_strategy" in text, "researcher_v2 must call the submit_strategy typed tool"
    # it must tell the agent NOT to shell out to sqlite3 / kub signal submit
    low = text.lower()
    assert "sqlite3" in low or "raw sql" in low, (
        "researcher_v2 should explicitly contrast typed tools vs raw sqlite3/CLI"
    )


def test_researcher_capacity_block() -> None:
    text = _read(RESEARCHER)
    low = text.lower()
    # capital floor numbers from §3 Capacity-Aware Strategy Design
    assert "1,500" in text or "1.5" in text, "missing $1.5k capital floor"
    assert "2,500" in text or "2.5" in text, "missing $2.5k capital floor"
    assert "min_capital_usd" in text, "must instruct reporting min_capital_usd"
    assert "execution_style" in text, "must instruct reporting execution_style"
    assert "low turnover" in low, "missing low-turnover capacity guidance"


def test_researcher_gauntlet_antipatterns_table() -> None:
    text = _read(RESEARCHER)
    low = text.lower()
    assert "anti-pattern" in low, "missing gauntlet anti-patterns table"
    # the table must name concrete gauntlet failure modes
    assert "cost sensitivity" in low, "anti-patterns must reference cost sensitivity"
    assert "regime" in low, "anti-patterns must reference regime robustness"
    assert "stationarity" in low, "anti-patterns must reference stationarity"


def test_researcher_references_version_pointer() -> None:
    text = _read(RESEARCHER)
    assert "researcher_prompt_version" in text, (
        "researcher_v2 must reference its launch_config version pointer"
    )
    assert "v2" in text


# ---------------------------------------------------------------------------
# code_reviewer_v1.md — the six §4 CODE-review checks
# ---------------------------------------------------------------------------

def test_code_reviewer_is_code_review_not_market_review() -> None:
    text = _read(CODE_REVIEWER)
    low = text.lower()
    assert "code review" in low, "code_reviewer_v1 must state it is a CODE review"
    assert "not market review" in low or "not a market review" in low, (
        "code_reviewer_v1 must distinguish itself from market/hypothesis review"
    )


def test_code_reviewer_has_six_checks() -> None:
    text = _read(CODE_REVIEWER)
    low = text.lower()
    assert "look-ahead" in low or "look ahead" in low, "missing look-ahead check"
    assert "survivorship" in low, "missing survivorship check"
    assert "listings" in low, "survivorship check must cross-ref the listings PIT table"
    assert "hypothesis" in low, "missing implementation<->hypothesis check"
    assert "snoop" in low, "missing data-snooping check"
    assert "quality_notes" in low, "data-dependency check must cross-ref catalog quality_notes"
    assert "pyth" in low, "data-dependency check must name Pyth volume = auto-fail"
    assert "execution" in low and "safety" in low, "missing execution-safety checklist"


def test_code_reviewer_execution_safety_checklist_items() -> None:
    text = _read(CODE_REVIEWER)
    low = text.lower()
    assert "reduce-only" in low or "reduce only" in low, "checklist missing reduce-only item"
    assert "bounded" in low, "checklist missing bounded position size item"
    assert "turnover" in low, "checklist missing turnover-vs-execution_style consistency"
    assert "missing data" in low, "checklist missing 'handles missing data without crashing'"


def test_code_reviewer_structured_verdict() -> None:
    text = _read(CODE_REVIEWER)
    low = text.lower()
    assert "verdict" in low, "code_reviewer_v1 must emit a structured verdict"
    assert "json" in low or "{" in text, "verdict must be machine-parseable (structured)"


def test_code_reviewer_runs_on_survivors_only() -> None:
    low = _read(CODE_REVIEWER).lower()
    assert "survivor" in low or "gauntlet survivor" in low, (
        "code_reviewer_v1 must state it runs only on gauntlet survivors"
    )


def test_code_reviewer_references_version_pointer() -> None:
    text = _read(CODE_REVIEWER)
    assert "code_reviewer_prompt_version" in text, (
        "code_reviewer_v1 must reference its launch_config version pointer"
    )


# ---------------------------------------------------------------------------
# analyst_v1.md — §6 lesson extraction fields
# ---------------------------------------------------------------------------

def test_analyst_extracts_six_lesson_fields() -> None:
    low = _read(ANALYST).lower()
    for field in [
        "observation",
        "hypothesis",
        "prescription",
        "condition",
        "failure margin",
        "causal",
    ]:
        assert field in low, f"analyst_v1 missing lesson field: {field}"


def test_analyst_covers_outcome_sources() -> None:
    low = _read(ANALYST).lower()
    assert "gauntlet" in low, "analyst must handle gauntlet_rejection outcomes"
    assert "code review" in low or "code_review" in low, "analyst must handle code_review_failure outcomes"
    assert "paper" in low, "analyst must handle paper_failure outcomes"


def test_analyst_emits_structured_lesson() -> None:
    text = _read(ANALYST)
    low = text.lower()
    assert "lesson_type" in text or "lesson type" in low, "analyst must classify lesson_type"
    assert "json" in low or "{" in text, "analyst lesson output must be structured"


if __name__ == "__main__":
    import sys

    sys.exit(pytest.main([__file__, "-v"]))
