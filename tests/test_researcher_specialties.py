"""Researcher prompts can carry per-agent specialties.

POC paper book is dominated by weekly/event-gated strats — they trade
once a week or wait for rare flushes, so the dashboard sits idle for
days. Designate one researcher as the high-frequency specialist:
proposes strategies that fire >=1 trade/day, NOT by lowering quality
bars but by ruling out the slow-cadence theme classes.
"""
from __future__ import annotations


def test_default_researcher_prompt_has_no_specialty():
    """Researchers without a specialty get the standard prompt."""
    from orchestrator.scheduler import _build_researcher_prompt
    prompt = _build_researcher_prompt("researcher_alice")
    assert "researcher_alice" in prompt
    assert "HIGH-FREQUENCY" not in prompt
    assert "1 trade/day" not in prompt


def test_hf_specialist_prompt_contains_high_frequency_mandate():
    """The HF specialist's prompt must explicitly ban low-cadence themes
    and require >=1 trade/day. Without this, the agent regresses to the
    default theme distribution and the paper book stays idle."""
    from orchestrator.scheduler import _build_researcher_prompt, HIGH_FREQUENCY_SPECIALISTS
    assert HIGH_FREQUENCY_SPECIALISTS, "no HF specialist configured"
    spec_id = next(iter(HIGH_FREQUENCY_SPECIALISTS))
    prompt = _build_researcher_prompt(spec_id)
    assert spec_id in prompt
    # Must mention the cadence mandate
    assert "HIGH-FREQUENCY" in prompt or "high-frequency" in prompt
    assert "1 trade/day" in prompt or "365 trades/year" in prompt
    # Must explicitly forbid weekly/monthly gates
    assert "weekly" in prompt.lower() or "monthly" in prompt.lower()
    # Must NOT lower quality bars (no mention of relaxing oos/walk-forward)
    assert "lower" not in prompt or "quality bars" in prompt.lower()


def test_hf_specialist_prompt_extends_base_prompt():
    """Specialty addendum sits on top of the base prompt — not a replacement.
    Researcher still needs the reproducibility gate, the kub submit step, etc."""
    from orchestrator.scheduler import _build_researcher_prompt, HIGH_FREQUENCY_SPECIALISTS
    spec_id = next(iter(HIGH_FREQUENCY_SPECIALISTS))
    prompt = _build_researcher_prompt(spec_id)
    # Base prompt anchors that must survive
    assert "kub signal submit" in prompt
    assert "prelim_backtest.json" in prompt
    assert "REPRODUCIBILITY" in prompt or "reproducibility" in prompt
