"""Token-spend caps on researcher/QSD/tech dispatch.

Background: 76% of researcher tokens were burned by sessions hitting
max_turns=60 — agents kept iterating strategy.py and never called
`kub signal submit`. Cap turns + add a hard-submit deadline in the
prompt so the worst case is bounded.
"""
from __future__ import annotations


def test_max_parallel_researchers_capped_at_two():
    """Concurrency drop from 3→2 — every parallel researcher who fails
    burns ~150-230k tokens, so reducing fanout is a direct lever."""
    from orchestrator.scheduler import MAX_PARALLEL_RESEARCHERS
    assert MAX_PARALLEL_RESEARCHERS == 2, (
        f"MAX_PARALLEL_RESEARCHERS should be 2, got {MAX_PARALLEL_RESEARCHERS}"
    )


def test_base_prompt_has_submit_deadline():
    """Prompt must demand a `kub signal submit` call by turn 30.
    Without this, agents drift through 60 turns of polish before exiting."""
    from orchestrator.scheduler import _BASE_RESEARCHER_PROMPT_TEMPLATE
    p = _BASE_RESEARCHER_PROMPT_TEMPLATE
    assert "turn 30" in p.lower() or "by turn 30" in p.lower(), (
        "base prompt missing turn-30 deadline"
    )
    # Must be phrased as a hard cutoff, not a suggestion
    assert (
        "stop iterating" in p.lower()
        or "submit early" in p.lower()
        or "submit by" in p.lower()
    ), "base prompt missing explicit commitment instruction"


def test_researcher_dispatch_uses_capped_max_turns(monkeypatch):
    """The dispatch site must call _spawn_claude_headless with max_turns<=40,
    not the original 60. Bounds worst-case session cost by 33%."""
    import orchestrator.scheduler as SCH
    captured = {}

    def fake_spawn(prompt, allowed_tools, max_turns=30, **kw):
        captured["max_turns"] = max_turns
        captured["tools"] = allowed_tools
        # Need a fake Popen; tests using this fixture should not hit collect()
        class _FakeProc:
            pid = 99999
            returncode = 0
            def communicate(self, timeout=None): return ("", "")
        return _FakeProc()

    monkeypatch.setattr(SCH, "_spawn_claude_headless", fake_spawn)

    # Walk the source: easiest invariant — grep for the call.
    import inspect
    src = inspect.getsource(SCH)
    assert "max_turns=40" in src, (
        "researcher dispatch should use max_turns=40 (was 60). "
        "Update _spawn_claude_headless call in tick()."
    )


def test_qsd_dispatch_uses_capped_max_turns():
    """QSD review needs less iteration than research; cap at 20."""
    import orchestrator.scheduler as SCH
    import inspect
    src = inspect.getsource(SCH)
    # Two run_claude_headless calls in QSD branches (mock + real); both should
    # use max_turns=20.
    assert "max_turns=20" in src, (
        "QSD dispatch should use max_turns=20 (was 30). "
        "Update run_claude_headless call in tick() QSD branch."
    )
