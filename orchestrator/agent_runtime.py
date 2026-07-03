"""P0.6 — the single Claude Agent SDK wrapper.

This is the ONLY module that calls `claude_agent_sdk.query` directly. Every
agent invocation in the firm funnels through `run_agent_session`, so the
billing guarantee (subscription OAuth, never an API key) and the deny-by-default
tool firewall are enforced in exactly one place.

Billing-critical (KUBERA_V2_DESIGN.md §0b): programmatic agent calls MUST take
the Agent SDK / subscription path. The SDK silently prefers ANTHROPIC_API_KEY
over subscription OAuth, which would bill a pay-as-you-go API account instead of
the Max plan's Agent SDK credit pool. So we (1) hard-fail if the key is present
in our environment, and (2) scrub it to "" in the child env — the same
belt-and-suspenders scripts/verify_billing.py uses.
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ResultMessage,
    query,
)

ROOT = Path(__file__).resolve().parent.parent

# Canonical model aliases per role (design rule: aliases, never dated
# snapshots). Mirrors scripts/verify_billing.py and KUBERA_V2_DESIGN.md §10.
MODELS = {
    "researcher": "opus",
    "qsd": "sonnet",
    "tech": "sonnet",
    "analyst": "sonnet",
    "verify": "haiku",
    "data_agent": "sonnet",
}


@dataclass
class SessionResult:
    session_sdk_id: Optional[str]
    cost_usd: float
    is_error: bool
    num_turns: int
    result_text: Optional[str]
    structured_output: Optional[dict]
    model: str
    stop_reason: Optional[str]
    errors: Optional[list]


def _build_pretool_firewall(allowed_tools):
    """Build a PreToolUse hook that denies any tool not in `allowed_tools`.

    Why a second layer exists (defense in depth on the money path): `allowed_tools`
    on ClaudeAgentOptions is *configuration* the CLI consults; this hook is
    *enforcement* that runs in-process on every tool call. If a future SDK/CLI
    change ever loosened how allowed_tools is honored, the firewall still
    deny-by-defaults anything we didn't explicitly authorize for the session —
    important when sessions can touch capital-adjacent state.
    """
    allowed = set(allowed_tools or ())

    async def _firewall(input_data, tool_use_id, context):
        tool_name = input_data.get("tool_name", "")
        if tool_name in allowed:
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    f"agent_runtime firewall: tool {tool_name!r} is not in this "
                    f"session's allowed_tools"
                ),
            }
        }

    return _firewall


def run_agent_session(
    role: str,
    prompt: str,
    *,
    model: str,
    allowed_tools=(),
    mcp_servers: Optional[dict] = None,
    max_turns: int = 30,
    max_budget_usd: float,
    system_prompt: Optional[str] = None,
    output_schema: Optional[dict] = None,
    cwd: Path = ROOT,
    timeout_s: float = 1800,
) -> SessionResult:
    """Run one Agent SDK session and collapse its ResultMessage to a
    SessionResult. Never raises on SDK-side errors — those surface as
    is_error=True. The only hard failure is the ANTHROPIC_API_KEY guard.
    """
    # (1) Money-path guard: refuse to proceed if the API key is present, rather
    # than silently billing the wrong account. Mirrors verify_billing.py.
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is set; the Agent SDK would bill the API account "
            "instead of the Max plan's Agent SDK credit pool. Unset it before "
            "running agent sessions."
        )

    from claude_agent_sdk import HookMatcher

    allowed_list = list(allowed_tools or ())

    options_kwargs: dict[str, Any] = dict(
        model=model,
        max_turns=max_turns,
        max_budget_usd=max_budget_usd,
        allowed_tools=allowed_list,
        permission_mode="dontAsk",
        # Hermetic sessions (regression 2026-06-12): without these, the CLI
        # loads the operator's user settings — plugins, personal MCP servers
        # (Gmail/Calendar/...), builtin tools (Bash, ToolSearch) — into every
        # agent session. Agents get ONLY the MCP tools explicitly passed in.
        setting_sources=[],
        tools=[],
        # (2) Belt-and-suspenders scrub for the CLI subprocess: even with the
        # guard above, ensure the child never inherits a key.
        env={"ANTHROPIC_API_KEY": ""},
        cwd=str(cwd),
        hooks={"PreToolUse": [HookMatcher(hooks=[_build_pretool_firewall(allowed_list)])]},
    )
    if system_prompt is not None:
        options_kwargs["system_prompt"] = system_prompt
    if mcp_servers:
        options_kwargs["mcp_servers"] = mcp_servers
    if output_schema is not None:
        options_kwargs["output_format"] = {"type": "json_schema", "schema": output_schema}

    options = ClaudeAgentOptions(**options_kwargs)

    async def _run() -> Optional[ResultMessage]:
        result: Optional[ResultMessage] = None
        async for message in query(prompt=prompt, options=options):
            if isinstance(message, ResultMessage):
                result = message
        return result

    try:
        result = asyncio.run(asyncio.wait_for(_run(), timeout=timeout_s))
    except asyncio.TimeoutError:
        return SessionResult(
            session_sdk_id=None,
            cost_usd=0.0,
            is_error=True,
            num_turns=0,
            result_text=None,
            structured_output=None,
            model=model,
            stop_reason="timeout",
            errors=["timeout"],
        )
    except Exception as exc:  # noqa: BLE001
        # The SDK raises mid-stream for in-protocol failures (e.g. "Reached
        # maximum number of turns") instead of yielding an error ResultMessage
        # (observed 0.2.97, 2026-06-12). The wrapper contract is: callers get a
        # SessionResult, never an SDK exception.
        msg = str(exc)
        stop = "max_turns" if "maximum number of turns" in msg.lower() else "sdk_error"
        return SessionResult(
            session_sdk_id=None,
            cost_usd=0.0,
            is_error=True,
            num_turns=0,
            result_text=None,
            structured_output=None,
            model=model,
            stop_reason=stop,
            errors=[msg],
        )

    if result is None:
        return SessionResult(
            session_sdk_id=None,
            cost_usd=0.0,
            is_error=True,
            num_turns=0,
            result_text=None,
            structured_output=None,
            model=model,
            stop_reason="no_result",
            errors=["no ResultMessage received from SDK"],
        )

    return SessionResult(
        session_sdk_id=result.session_id,
        cost_usd=float(result.total_cost_usd or 0.0),
        is_error=bool(result.is_error),
        num_turns=int(result.num_turns or 0),
        result_text=result.result,
        structured_output=result.structured_output,
        model=model,
        stop_reason=result.stop_reason,
        errors=result.errors,
    )
