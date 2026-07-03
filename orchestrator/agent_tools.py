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

# The strategy schema is loaded VERBATIM from schemas/strategy.schema.json —
# one source of truth, surfaced to the model up front by the submit_strategy
# tool (KUBERA_V2_DESIGN.md §3b Fix 1 / E5).
_STRATEGY_SCHEMA = json.loads(
    (Path(__file__).resolve().parent.parent / "schemas" / "strategy.schema.json").read_text()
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


# The submit_strategy tool surface: the model passes the full strategy dict
# (validated against strategy.schema.json) PLUS the strategy code and declared
# metadata that pre-flight needs. Pre-flight runs SYNCHRONOUSLY inside this
# tool turn (§3b Fix 1) — a failure comes back structured so the researcher
# fixes and resubmits in-session (bounded to MAX_RESUBMITS).
_SUBMIT_STRATEGY_SCHEMA = {
    "type": "object",
    "properties": {
        "strategy": {
            **_STRATEGY_SCHEMA,
            "description": (
                "The full strategy submission dict. Validated against this "
                "same strategy.schema.json."
            ),
        },
        "strategy_code": {
            "type": "string",
            "description": (
                "Full text of the strategy's generate_signal(market_data) "
                "implementation. Runs through the AST denylist + empty-env "
                "sandbox during pre-flight."
            ),
        },
        "declared_meta": {
            "type": "object",
            "description": (
                "Pre-flight metadata: theme, market, coins, execution_style, "
                "data_tables."
            ),
        },
    },
    "required": ["strategy", "strategy_code", "declared_meta"],
}


@tool("submit_strategy", "Submit a gauntlet-bound strategy. Runs pre-flight "
                         "sanity checks SYNCHRONOUSLY (compiles+runs sandboxed, "
                         "non-constant/finite signal, catalog tables, prelim "
                         "Sharpe, no forbidden-direction match). On failure "
                         "returns a structured result so you can fix and "
                         "resubmit in this session (max 2 resubmits).",
      _SUBMIT_STRATEGY_SCHEMA)
async def submit_strategy_tool(args: dict[str, Any]) -> dict[str, Any]:
    # Lazy imports keep the SDK tool module import-time light and avoid pulling
    # the full research/gauntlet graph until a strategy is actually submitted.
    import json as _json

    from orchestrator.ledger import ledger
    from research.submit import submit_strategy

    strategy_code = args["strategy_code"]
    declared_meta = args["declared_meta"]

    # Per-session pre-flight state lives on the module so the resubmit budget
    # persists across this session's tool turns (one SubmitSession per session).
    session = _get_submit_session()

    with ledger() as conn:
        result = submit_strategy(conn, strategy_code, declared_meta, session)

    if result.get("preflight") == "passed":
        text = (
            "PRE-FLIGHT PASSED: strategy cleared all six sanity checks "
            f"(prelim Sharpe {result.get('prelim_sharpe', 0):.3f}). It is "
            "queued for the gauntlet."
        )
    else:
        ended = result.get("session_ended")
        text = (
            f"PRE-FLIGHT FAILED [{result.get('check')}]: "
            f"{result.get('detail')}. "
            + ("Resubmit budget exhausted — session ending; this failure is "
               "logged." if ended else
               "Fix and resubmit in this session.")
        )

    return {
        "content": [{"type": "text", "text": text}],
        "_preflight_result": _json.dumps(result),
    }


# The request_data tool (KUBERA_V2_DESIGN.md §1 lines 745-765, P3-DAG-1/E14):
# the researcher flags missing data and moves on — fulfillment is async via
# the Data Agent; the dataset appears in the catalog for the NEXT cycle.
# Validation and dedup (priority bump + blocked_strategies append, never
# re-enqueue) live in datax.requests.submit_data_request, not here.
_REQUEST_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "dataset_name": {
            "type": "string",
            "description": "Identifier-safe dataset name, e.g. "
                           "hyperliquid_sol_liquidations_hourly. Becomes the "
                           "DuckDB table name.",
        },
        "description": {
            "type": "string",
            "description": "Human-readable purpose of the dataset.",
        },
        "required_columns": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "type": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["name", "type"],
            },
            "description": "Exact column specs the dataset must have.",
        },
        "frequency": {
            "type": "string",
            "enum": ["1h", "1d", "8h", "tick"],
        },
        "market": {
            "type": "string",
            "description": "e.g. SOL-PERP, BTC-PERP, or ALL.",
        },
        "min_start_date": {
            "type": "string",
            "description": "Earliest date needed, e.g. 2024-01-01.",
        },
        "source_hint": {
            "type": "string",
            "description": "Where to look, e.g. 'try Hyperliquid API /info'.",
        },
        "priority": {
            "type": "integer",
            "description": "1=nice-to-have .. 5=blocks multiple strategies.",
        },
        "strategy_id": {
            "type": "string",
            "description": "Strategy blocked on this data, if any.",
        },
        "requested_by": {
            "type": "string",
            "description": "Your agent id.",
        },
    },
    "required": ["dataset_name", "description", "required_columns",
                 "frequency", "market", "min_start_date"],
}


@tool("request_data", "Request a new dataset from the Data Team. Fulfilled "
                      "asynchronously — do NOT wait for it; use available "
                      "data this session and the dataset will be in the "
                      "catalog on a future cycle. Duplicate requests bump "
                      "the existing request's priority instead of "
                      "re-enqueueing.", _REQUEST_DATA_SCHEMA)
async def request_data_tool(args: dict[str, Any]) -> dict[str, Any]:
    from datax.requests import submit_data_request
    from orchestrator.ledger import ledger

    kwargs = {k: args[k] for k in (
        "dataset_name", "description", "required_columns", "frequency",
        "market", "min_start_date", "source_hint", "priority", "strategy_id",
        "requested_by") if k in args}

    try:
        with ledger() as conn:
            out = submit_data_request(conn, **kwargs)
    except ValueError as exc:
        return {"content": [{"type": "text", "text":
                f"REJECTED: {exc}. Fix the request and resubmit."}]}

    status = out["status"]
    if status == "already_available":
        text = (f"ALREADY AVAILABLE: dataset {out['dataset_id']} covers this "
                "request — query the data catalog and use it now.")
    elif status == "already_in_progress":
        text = (f"ALREADY IN PROGRESS: request {out['request_id']} covers "
                f"this dataset (priority now {out['priority']}). Your "
                "strategy was added to its blocked list. Use available data "
                "this session.")
    else:
        text = (f"QUEUED: request {out['request_id']} filed at queue "
                f"position {out['queue_position']}. Fulfilled "
                "asynchronously — use available data this session.")
    return {"content": [{"type": "text", "text": text}]}


# Module-level per-session pre-flight state. The SDK runs one researcher session
# as one process; a fresh SubmitSession is created on first submit and reused
# across that session's tool turns so the resubmit budget is enforced.
_SUBMIT_SESSION = None


def _get_submit_session():
    global _SUBMIT_SESSION
    if _SUBMIT_SESSION is None:
        from research.submit import SubmitSession
        _SUBMIT_SESSION = SubmitSession()
    return _SUBMIT_SESSION


def reset_submit_session(session_id: int | None = None) -> None:
    """Start a fresh pre-flight session (call at the top of each researcher
    session so resubmit budgets don't bleed across sessions)."""
    global _SUBMIT_SESSION
    from research.submit import SubmitSession
    _SUBMIT_SESSION = SubmitSession(session_id=session_id)


def build_researcher_mcp_server():
    """Create the in-process SDK MCP server exposing the researcher submit
    tools. The tools appear to the model as
    mcp__kubera_researcher__submit_signal and ...__submit_strategy."""
    return create_sdk_mcp_server(
        name="kubera_researcher",
        version="1.0.0",
        tools=[submit_signal_tool, submit_strategy_tool, request_data_tool],
    )
