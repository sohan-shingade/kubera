"""P0.6 — typed researcher submit tool for the Agent SDK.

The submit_signal tool is the SDK-facing surface a researcher session calls to
file a submission. It does NOT re-implement validation: it delegates to the
existing `orchestrator.submit_signal`, which runs the mechanical validators,
the AST check on strategy.py, the correlation pre-flight, and the ledger write.
The tool's only job is to marshal the model's arguments into that call and
report accepted/rejected + reasons back to the model.

`build_researcher_mcp_server()` wraps the tool as an in-process SDK MCP server;
its tool surfaces to the model as `mcp__kubera_researcher__submit_signal`.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool

# The nested signal schema is loaded VERBATIM from schemas/signal.schema.json —
# the same file orchestrator.submit_signal validates against. One source of
# truth, surfaced to the model up front. (Regression 2026-06-12: a bare-object
# description here made the model discover required fields one rejection at a
# time and burn its turn budget.)
_SIGNAL_SCHEMA = json.loads(
    (Path(__file__).resolve().parent.parent / "schemas" / "signal.schema.json").read_text()
)

_SUBMIT_SCHEMA = {
    "type": "object",
    "properties": {
        "signal": {
            **_SIGNAL_SCHEMA,
            "description": (
                "The full signal submission dict. Validated server-side by "
                "orchestrator.submit_signal against this same schema."
            ),
        },
        "strategy_py_content": {
            "type": "string",
            "description": "Optional full text of the Flint Strategy class.",
        },
        "prelim_backtest_result": {
            "type": "object",
            "description": "Optional researcher pre-submission bridge backtest result dict.",
        },
    },
    "required": ["signal"],
}


@tool("submit_signal", "Submit a research signal for review. Runs mechanical "
                        "validation and files it; returns whether it was accepted "
                        "for QSD review or rejected, with reasons.", _SUBMIT_SCHEMA)
async def submit_signal_tool(args: dict[str, Any]) -> dict[str, Any]:
    # Import lazily so the SDK tool module has no import-time dependency on the
    # full orchestrator package graph.
    from orchestrator import submit_signal

    signal = args["signal"]
    strategy_py_content = args.get("strategy_py_content")
    prelim_backtest_result = args.get("prelim_backtest_result")

    accepted, signal_id, failures = submit_signal(
        signal,
        strategy_py_content=strategy_py_content,
        prelim_backtest_result=prelim_backtest_result,
    )

    if accepted:
        text = (
            f"ACCEPTED: signal {signal_id} passed mechanical validation and is "
            f"now in the under_review queue for QSD review."
        )
    else:
        reasons = "; ".join(
            f"[{f.category}] {f.message}"
            + (f" (fix: {f.suggested_fix})" if f.suggested_fix else "")
            for f in failures
        ) or "no specific reasons returned"
        text = f"REJECTED: signal {signal_id} failed validation. Reasons: {reasons}"

    return {"content": [{"type": "text", "text": text}]}


def build_researcher_mcp_server():
    """Create the in-process SDK MCP server exposing the researcher submit tool.
    The tool appears to the model as mcp__kubera_researcher__submit_signal."""
    return create_sdk_mcp_server(
        name="kubera_researcher",
        version="1.0.0",
        tools=[submit_signal_tool],
    )
