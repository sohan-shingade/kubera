"""Bug-loop (CLAUDE.md): scheduler real-mode researcher dispatch must use
build_dynamic_context() + researcher_v2.md, not the hardcoded v1 prompt.

RED-first per CLAUDE.md bug loop.

Finding: scheduler.py lines 1976-2002 build a hardcoded prompt_template
referencing '.claude/agents/researcher_flint.md'. build_dynamic_context() from
research/context.py has zero callers in production. The E12 integration wire is
missing — lesson/calibration feedback loop is inert in production.

These tests verify:

  1. The real-mode SDK dispatch passes the output of build_dynamic_context() as
     the user-message prompt (not the v1 hardcoded template).
  2. The real-mode SDK dispatch passes researcher_v2.md content as system_prompt
     (not relying on the agent to read the file itself).
  3. Mock mode is unaffected (mock branch never calls build_dynamic_context).

All tests use temp DBs; firm/ledger.db is never touched. No real claude call.
"""
from __future__ import annotations

import importlib
import sqlite3
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _init_temp_ledger(tmp_path, monkeypatch):
    """Return an sqlite3.Connection to a fresh temp ledger with migrations."""
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=True)
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c, db_path


def _seed_researcher(conn, agent_id="researcher_v2_test"):
    """Insert a minimal researcher agent row."""
    conn.execute(
        "INSERT OR IGNORE INTO agents (agent_id, role, active, created_at)"
        " VALUES (?, 'researcher', 1, '2026-01-01T00:00:00Z')",
        (agent_id,),
    )
    conn.commit()


# ---------------------------------------------------------------------------
# RED-1: prompt must NOT contain researcher_flint.md reference after fix.
# Before fix: prompt_template hardcodes '.claude/agents/researcher_flint.md'.
# After fix:  prompt comes from build_dynamic_context(), which never mentions
#             researcher_flint.md.
# ---------------------------------------------------------------------------

def test_real_mode_researcher_dispatch_does_not_use_v1_hardcoded_prompt(
    tmp_path, monkeypatch
):
    """Real-mode SDK dispatch must NOT send the v1 hardcoded prompt template
    that references '.claude/agents/researcher_flint.md' (the dead v1 path).

    This test FAILS before the fix and passes after.
    """
    import orchestrator
    import orchestrator.scheduler as sched
    import orchestrator.strategy_config as _sc

    conn, db_path = _init_temp_ledger(tmp_path, monkeypatch)
    _seed_researcher(conn)
    conn.close()

    # Route tick() through SDK backend so _use_sdk = True.
    monkeypatch.setattr(_sc, "agent_backend", lambda: "sdk")

    # Patch orchestrator.FIRM_ROOT (the canonical, call-time-resolved knob —
    # see orchestrator/scheduler.py's _firm_root()) so the HALT file check uses
    # a temp dir (no HALT file). Also patch the deprecated scheduler.FIRM_ROOT
    # alias for good measure (mirrors tests/test_agent_tools.py's
    # fresh_orchestrator fixture); scheduler.py itself no longer reads it.
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", tmp_path)
    monkeypatch.setattr(sched, "FIRM_ROOT", tmp_path)

    # Neutralize auto_promote and paper-tick (unrelated to the tested path).
    monkeypatch.setattr(sched, "auto_promote", lambda: [])
    monkeypatch.setattr(sched, "tick_paper_trading", lambda mock_mode=False: 0)
    monkeypatch.setattr(sched, "_real_tick_paper_trading", lambda: 0)

    # Capture the user-message prompt passed to run_claude_headless_sdk.
    captured_prompts: list[str] = []

    class _FakeSDKResult:
        cost_usd = 0.0
        session_sdk_id = "fake-sdk-id"
        model = "claude-test"
        total_input_tokens = 0
        total_output_tokens = 0
        total_cache_read_tokens = 0
        total_cache_creation_tokens = 0

    def _fake_sdk(role, prompt, allowed_tools, **kw):
        captured_prompts.append(prompt)
        import json
        out = json.dumps({"total_cost_usd": 0.0, "usage": {}})
        return 0, out, _FakeSDKResult()

    monkeypatch.setattr(sched, "run_claude_headless_sdk", _fake_sdk)

    # Neutralize the MCP server builder (not under test).
    import orchestrator.agent_tools as _at
    monkeypatch.setattr(_at, "build_researcher_mcp_server", lambda: {})

    # Neutralize gauntlet/QSD/tech paths (no signals in queue).
    # under_review_count = 0, approved_count = 0 → only researcher fires.

    sched.tick(mock=False)

    assert captured_prompts, (
        "run_claude_headless_sdk was never called — researcher was not dispatched"
    )
    for prompt in captured_prompts:
        assert "researcher_flint.md" not in prompt, (
            f"Real-mode prompt still references researcher_flint.md (v1 hardcode):\n"
            f"{prompt[:300]}"
        )


# ---------------------------------------------------------------------------
# RED-2: system_prompt must be loaded from researcher_v2.md.
# Before fix: run_claude_headless_sdk is called with NO system_prompt kwarg.
# After fix:  system_prompt kwarg contains the content of researcher_v2.md.
# ---------------------------------------------------------------------------

def test_real_mode_researcher_dispatch_passes_researcher_v2_system_prompt(
    tmp_path, monkeypatch
):
    """Real-mode SDK dispatch must pass researcher_v2.md content as system_prompt.

    This test FAILS before the fix (no system_prompt kwarg at all) and passes
    after (system_prompt contains the v2 static prompt text).
    """
    import orchestrator
    import orchestrator.scheduler as sched
    import orchestrator.strategy_config as _sc

    conn, db_path = _init_temp_ledger(tmp_path, monkeypatch)
    _seed_researcher(conn)
    conn.close()

    monkeypatch.setattr(_sc, "agent_backend", lambda: "sdk")
    # Patch orchestrator.FIRM_ROOT (canonical, call-time-resolved) so the HALT
    # check uses a temp dir; scheduler.FIRM_ROOT is a deprecated alias no
    # longer read internally, patched here too for belt-and-suspenders.
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", tmp_path)
    monkeypatch.setattr(sched, "FIRM_ROOT", tmp_path)
    monkeypatch.setattr(sched, "auto_promote", lambda: [])
    monkeypatch.setattr(sched, "tick_paper_trading", lambda mock_mode=False: 0)
    monkeypatch.setattr(sched, "_real_tick_paper_trading", lambda: 0)

    captured_kwargs: list[dict] = []

    class _FakeSDKResult:
        cost_usd = 0.0
        session_sdk_id = "fake-sdk-id"
        model = "claude-test"
        total_input_tokens = 0
        total_output_tokens = 0
        total_cache_read_tokens = 0
        total_cache_creation_tokens = 0

    def _fake_sdk(role, prompt, allowed_tools, **kw):
        captured_kwargs.append({"role": role, "prompt": prompt, **kw})
        import json
        out = json.dumps({"total_cost_usd": 0.0, "usage": {}})
        return 0, out, _FakeSDKResult()

    monkeypatch.setattr(sched, "run_claude_headless_sdk", _fake_sdk)

    import orchestrator.agent_tools as _at
    monkeypatch.setattr(_at, "build_researcher_mcp_server", lambda: {})

    sched.tick(mock=False)

    researcher_calls = [c for c in captured_kwargs if c.get("role") == "researcher"]
    assert researcher_calls, "No SDK call with role='researcher' was made"

    for call in researcher_calls:
        assert "system_prompt" in call, (
            "run_claude_headless_sdk for researcher must receive system_prompt kwarg "
            "(researcher_v2.md content); got no system_prompt"
        )
        sp = call["system_prompt"]
        # researcher_v2.md must be a non-trivial prompt (not empty / placeholder).
        assert len(sp) > 200, (
            f"system_prompt appears too short to be researcher_v2.md: {len(sp)} chars"
        )
        # Must NOT contain the old v1 agent file reference.
        assert "researcher_flint.md" not in sp, (
            "system_prompt must be researcher_v2.md content, not a v1 reference"
        )


# ---------------------------------------------------------------------------
# RED-3: build_dynamic_context() must be called during real-mode dispatch.
# Before fix: it is never called (zero callers outside tests / context.py self).
# After fix:  it is called once per researcher dispatched.
# ---------------------------------------------------------------------------

def test_real_mode_researcher_dispatch_calls_build_dynamic_context(
    tmp_path, monkeypatch
):
    """build_dynamic_context must be called during real-mode researcher dispatch.

    This test FAILS before the fix (build_dynamic_context is dead code in
    production) and passes after the wire is connected.
    """
    import orchestrator
    import orchestrator.scheduler as sched
    import orchestrator.strategy_config as _sc
    import research.context as ctx

    conn, db_path = _init_temp_ledger(tmp_path, monkeypatch)
    _seed_researcher(conn)
    conn.close()

    monkeypatch.setattr(_sc, "agent_backend", lambda: "sdk")
    # Patch orchestrator.FIRM_ROOT (canonical, call-time-resolved) so the HALT
    # check uses a temp dir; scheduler.FIRM_ROOT is a deprecated alias no
    # longer read internally, patched here too for belt-and-suspenders.
    monkeypatch.setattr(orchestrator, "FIRM_ROOT", tmp_path)
    monkeypatch.setattr(sched, "FIRM_ROOT", tmp_path)
    monkeypatch.setattr(sched, "auto_promote", lambda: [])
    monkeypatch.setattr(sched, "tick_paper_trading", lambda mock_mode=False: 0)
    monkeypatch.setattr(sched, "_real_tick_paper_trading", lambda: 0)

    call_count = {"n": 0}
    _real_bdc = ctx.build_dynamic_context

    def _spy_bdc(conn_, mode, **kw):
        call_count["n"] += 1
        return _real_bdc(conn_, mode, **kw)

    monkeypatch.setattr(ctx, "build_dynamic_context", _spy_bdc)

    class _FakeSDKResult:
        cost_usd = 0.0
        session_sdk_id = "fake-sdk-id"
        model = "claude-test"
        total_input_tokens = 0
        total_output_tokens = 0
        total_cache_read_tokens = 0
        total_cache_creation_tokens = 0

    def _fake_sdk(role, prompt, allowed_tools, **kw):
        import json
        out = json.dumps({"total_cost_usd": 0.0, "usage": {}})
        return 0, out, _FakeSDKResult()

    monkeypatch.setattr(sched, "run_claude_headless_sdk", _fake_sdk)

    import orchestrator.agent_tools as _at
    monkeypatch.setattr(_at, "build_researcher_mcp_server", lambda: {})

    sched.tick(mock=False)

    assert call_count["n"] >= 1, (
        f"build_dynamic_context was called {call_count['n']} times; "
        "expected >= 1 (it is dead code in production before the fix)"
    )
