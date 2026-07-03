"""P0.6 — Claude Agent SDK wrapper (orchestrator/agent_runtime.py).

Tests-first (CLAUDE.md bug loop). agent_runtime is THE single SDK boundary;
nothing else in the system calls claude_agent_sdk.query directly. These tests
monkeypatch the SDK at that boundary (a fake async iterator yielding a fake
ResultMessage) so NO real, metered SDK call is ever made.

Invariants under test:
  (a) happy path maps ResultMessage -> SessionResult field-for-field;
  (b) ANTHROPIC_API_KEY present -> RuntimeError (never silently bill the API,
      money-path guard mirrored from scripts/verify_billing.py);
  (c) timeout -> SessionResult(is_error=True, stop_reason='timeout');
  (d) output_schema -> ClaudeAgentOptions.output_format json_schema + the
      ResultMessage.structured_output is surfaced;
  (e) the PreToolUse firewall hook denies a tool NOT in allowed_tools and
      allows one that is (defense-in-depth, second layer on the money path);
  (f) budget/turn/model params are threaded through to ClaudeAgentOptions.
"""
from __future__ import annotations

import asyncio
import importlib
import os
from dataclasses import dataclass
from typing import Any, Optional

import pytest


@pytest.fixture
def runtime_mod():
    return importlib.import_module("orchestrator.agent_runtime")


@dataclass
class _FakeResult:
    """Mimics the subset of claude_agent_sdk.ResultMessage fields the wrapper
    reads. Field names match the real dataclass exactly."""
    session_id: str = "sess_fake_123"
    is_error: bool = False
    total_cost_usd: float = 0.0123
    num_turns: int = 4
    usage: Optional[dict] = None
    model_usage: Optional[dict] = None
    result: Optional[str] = "the answer"
    structured_output: Optional[dict] = None
    stop_reason: Optional[str] = "end_turn"
    errors: Optional[list] = None


def _install_fake_query(monkeypatch, runtime_mod, result_obj, *, capture=None):
    """Patch the query symbol the wrapper actually calls, plus make the
    wrapper's isinstance(msg, ResultMessage) check pass for our fake by
    pointing ResultMessage at _FakeResult. Returns nothing; `capture` (a dict)
    receives the ClaudeAgentOptions the wrapper built, for assertion."""

    async def fake_query(*, prompt, options):
        if capture is not None:
            capture["prompt"] = prompt
            capture["options"] = options
        yield result_obj

    monkeypatch.setattr(runtime_mod, "query", fake_query)
    # The wrapper filters messages with isinstance(msg, ResultMessage); make our
    # fake satisfy that at the boundary.
    monkeypatch.setattr(runtime_mod, "ResultMessage", _FakeResult)


def test_happy_path_maps_result_message_to_session_result(monkeypatch, runtime_mod):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cap: dict = {}
    _install_fake_query(monkeypatch, runtime_mod, _FakeResult(), capture=cap)

    res = runtime_mod.run_agent_session(
        "researcher", "do the thing",
        model="opus", max_budget_usd=1.0, allowed_tools=(),
    )
    assert res.session_sdk_id == "sess_fake_123"
    assert res.cost_usd == pytest.approx(0.0123)
    assert res.is_error is False
    assert res.num_turns == 4
    assert res.result_text == "the answer"
    assert res.stop_reason == "end_turn"
    assert cap["prompt"] == "do the thing"


def test_anthropic_api_key_present_raises_runtime_error(monkeypatch, runtime_mod):
    """Money-path guard: if ANTHROPIC_API_KEY is in the environment the SDK
    silently prefers it over subscription OAuth. The wrapper must refuse."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-be-here")
    _install_fake_query(monkeypatch, runtime_mod, _FakeResult())
    with pytest.raises(RuntimeError):
        runtime_mod.run_agent_session(
            "verify", "ping", model="haiku", max_budget_usd=0.5,
        )


def test_timeout_returns_error_session_result(monkeypatch, runtime_mod):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    async def slow_query(*, prompt, options):
        await asyncio.sleep(10)
        yield _FakeResult()

    monkeypatch.setattr(runtime_mod, "query", slow_query)
    monkeypatch.setattr(runtime_mod, "ResultMessage", _FakeResult)

    res = runtime_mod.run_agent_session(
        "qsd", "review", model="sonnet", max_budget_usd=1.0, timeout_s=0.05,
    )
    assert res.is_error is True
    assert res.stop_reason == "timeout"


def test_output_schema_surfaces_structured_output(monkeypatch, runtime_mod):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    schema = {"type": "object", "properties": {"x": {"type": "number"}}}
    cap: dict = {}
    _install_fake_query(
        monkeypatch, runtime_mod,
        _FakeResult(structured_output={"x": 42}),
        capture=cap,
    )

    res = runtime_mod.run_agent_session(
        "researcher", "emit json", model="opus", max_budget_usd=1.0,
        output_schema=schema,
    )
    assert res.structured_output == {"x": 42}
    opts = cap["options"]
    assert opts.output_format == {"type": "json_schema", "schema": schema}


def test_firewall_hook_denies_tool_not_in_allowed(monkeypatch, runtime_mod):
    """The PreToolUse firewall is the enforcement layer (allowed_tools is mere
    config). A tool name not in the session's allowed set must be denied."""
    hook = runtime_mod._build_pretool_firewall(allowed_tools=("Read", "mcp__x__y"))
    deny = asyncio.run(hook(
        {"hook_event_name": "PreToolUse", "tool_name": "Bash",
         "tool_input": {}, "tool_use_id": "tu1"},
        "tu1", {"signal": None},
    ))
    hso = deny["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny"


def test_firewall_hook_allows_tool_in_allowed(monkeypatch, runtime_mod):
    hook = runtime_mod._build_pretool_firewall(allowed_tools=("Read", "mcp__x__y"))
    out = asyncio.run(hook(
        {"hook_event_name": "PreToolUse", "tool_name": "Read",
         "tool_input": {}, "tool_use_id": "tu2"},
        "tu2", {"signal": None},
    ))
    # Allow = either an explicit allow decision or a non-blocking empty output.
    hso = out.get("hookSpecificOutput", {})
    assert hso.get("permissionDecision", "allow") != "deny"
    assert out.get("decision") != "block"


def test_budget_turn_model_params_threaded_to_options(monkeypatch, runtime_mod):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cap: dict = {}
    _install_fake_query(monkeypatch, runtime_mod, _FakeResult(), capture=cap)

    runtime_mod.run_agent_session(
        "tech", "impl", model="sonnet", max_budget_usd=2.5, max_turns=17,
        allowed_tools=("Read", "Bash"),
    )
    opts = cap["options"]
    assert opts.model == "sonnet"
    assert opts.max_budget_usd == 2.5
    assert opts.max_turns == 17
    # The env scrub belt-and-suspenders from verify_billing.py must be present.
    assert opts.env.get("ANTHROPIC_API_KEY") == ""
    assert opts.permission_mode == "dontAsk"
    # allowed_tools threaded through (used by both SDK config and the firewall).
    assert "Read" in opts.allowed_tools and "Bash" in opts.allowed_tools


def test_models_dict_has_role_aliases(runtime_mod):
    """Design rule: aliases, never dated snapshots."""
    assert runtime_mod.MODELS == {
        "researcher": "opus", "qsd": "sonnet", "tech": "sonnet",
        "analyst": "sonnet", "verify": "haiku", "data_agent": "sonnet",
    }


def test_sdk_exception_maps_to_session_result_not_raise(monkeypatch):
    """Regression (2026-06-12): SDK raises mid-stream on max-turns instead of
    yielding a ResultMessage. run_agent_session must map that to
    SessionResult(is_error=True, stop_reason='max_turns'), never leak."""
    from orchestrator import agent_runtime as ar

    async def fake_query(*, prompt, options):
        raise Exception("Claude Code returned an error result: Reached maximum number of turns (8)")
        yield  # pragma: no cover — makes this an async generator

    monkeypatch.setattr(ar, "query", fake_query)
    r = ar.run_agent_session("verify", "x", model="haiku", max_turns=1, max_budget_usd=0.01)
    assert r.is_error is True
    assert r.stop_reason == "max_turns"


def test_sdk_generic_exception_maps_to_sdk_error(monkeypatch):
    from orchestrator import agent_runtime as ar

    async def fake_query(*, prompt, options):
        raise Exception("transport exploded")
        yield  # pragma: no cover

    monkeypatch.setattr(ar, "query", fake_query)
    r = ar.run_agent_session("verify", "x", model="haiku", max_turns=1, max_budget_usd=0.01)
    assert r.is_error is True
    assert r.stop_reason == "sdk_error"
    assert any("transport exploded" in e for e in (r.errors or []))


def test_sessions_are_hermetic(monkeypatch):
    """Regression (2026-06-12): sessions inherited user settings — plugins,
    personal MCP servers (Gmail!), builtin tools (Bash, ToolSearch). Agent
    sessions must be hermetic: no filesystem settings, no builtin tools."""
    from orchestrator import agent_runtime as ar

    captured = {}

    async def fake_query(*, prompt, options):
        captured["options"] = options
        from claude_agent_sdk import ResultMessage
        yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1,
                            is_error=False, num_turns=1, session_id="s",
                            total_cost_usd=0.0, usage=None, result="ok")

    monkeypatch.setattr(ar, "query", fake_query)
    ar.run_agent_session("verify", "x", model="haiku", max_turns=1, max_budget_usd=0.01)
    o = captured["options"]
    assert o.setting_sources == [], "filesystem settings must not load"
    assert o.tools == [], "builtin tools must be off — agents get only explicit MCP tools"
