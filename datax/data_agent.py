"""datax.data_agent — the Data Agent LLM role (P3-DAG-1 / E14).

One Sonnet session per `data_requests` row (KUBERA_V2_DESIGN.md §1 "Data
Agent", audit OE-1: Scout + Engineer merged into one role; Data QA stays
deterministic and belongs to the runner, P3-DAG-2).

The load-bearing boundary (design line 806): the Data Agent WRITES ETL
scripts; it NEVER executes them. Execution belongs to the deterministic
runner (E15), inside the E12 sandbox (`research.sandbox.run_in_sandbox`
mode="data_agent") where the only network path is the `fetch_url()`
chokepoint gated by an allowed-hosts whitelist and no secrets exist in the
environment. That split closes the gap where an LLM under instruction
pressure fabricates data to satisfy a request.

Enforcement here, not just prompt-side:
  - the session's tool surface is ONLY the two kubera_data MCP tools (the
    agent_runtime deny-by-default firewall blocks everything else — no Bash,
    no Write, no execution surface);
  - register_etl_script validates the script STATICALLY (ast.parse — never
    exec/import) and rejects raw-network imports (requests/urllib/socket/
    flint providers) that could not run under the sandbox anyway;
  - a session that ends without registering a script or honestly marking the
    request unfulfillable leaves the request FAILED, never silently stuck.
"""
from __future__ import annotations

import ast
import json
import sqlite3
from pathlib import Path
from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool

ROOT = Path(__file__).resolve().parent.parent

# Where committed ETL scripts land (the download_*.py pattern). Module-level
# and resolved at call time so tests can monkeypatch it — NEVER bind it as a
# default argument (the 2026-06-05 LEDGER_PATH def-time-binding incident).
SCRIPTS_DIR = ROOT / "scripts"

PROMPT_PATH = ROOT / "prompts" / "data_agent_v1.md"

# The full tool surface of a Data Agent session. run_agent_session's
# deny-by-default PreToolUse firewall blocks anything not listed here.
ALLOWED_TOOLS = (
    "mcp__kubera_data__register_etl_script",
    "mcp__kubera_data__mark_request_unfulfillable",
)

# Modules an ETL script may not import: they imply raw network or process
# access that the E12 sandbox blocks (only the runner-provided fetch_url()
# chokepoint reaches the network, against an allowed-hosts whitelist).
_FORBIDDEN_IMPORT_ROOTS = {
    "requests", "urllib", "urllib3", "http", "httpx", "aiohttp", "socket",
    "subprocess", "os", "sys", "ctypes", "importlib", "flint",
}


def build_data_agent_prompt(request: dict) -> str:
    """Render the structured task text the Data Agent receives (design lines
    771-804): the exact required-column schema, coverage, source hints, and
    the output contract."""
    columns = json.loads(request["required_columns"])
    col_lines = "\n".join(
        f"- {c['name']} ({c['type']}): {c.get('description', '')}".rstrip()
        for c in columns
    )
    blocked = json.loads(request.get("blocked_strategies") or "[]")
    source_hint = request.get("source_hint") or "none given"
    lines = [
        f"TASK: Fulfill data request {request['request_id']}",
        "",
        f"Dataset: {request['dataset_name']}",
        f"Purpose: {request['description']}",
        "",
        "Required columns (the table must have EXACTLY these):",
        col_lines,
        "",
        f"Frequency: {request['frequency']}",
        f"Market: {request['market']}",
        f"Minimum start date: {request['min_start_date']}",
        f"Source hint: {source_hint}",
        f"Priority: {request.get('priority', 1)} "
        f"(blocks {len(blocked)} strategies)",
        "",
        "Your output:",
        "1. Write a Python ETL script and submit it via the "
        "register_etl_script tool. It will be committed to "
        f"scripts/download_{request['dataset_name']}.py.",
        "2. The script must define etl(params) -> list[dict], returning rows "
        "with EXACTLY the columns above (datetime values as UTC epoch-ms or "
        f"ISO-8601); the runner loads them into the {request['dataset_name']} "
        "table.",
        "3. You NEVER execute the script — the deterministic runner does, "
        "inside the sandbox (no secrets in env, egress limited to "
        "whitelisted data hosts).",
        "4. ALL network access in the script must go through the "
        "runner-provided fetch_url(url) chokepoint. NEVER import requests, "
        "urllib, socket, or flint providers — the sandbox blocks them and "
        "registration rejects them.",
        "5. NEVER fabricate data, proxies, or synthetic history. If the "
        "history does not exist at the source, register a forward-collection "
        "script with an honest start date, or call mark_request_unfulfillable "
        "with the reason.",
        "6. All timestamps UTC; funding rates stored as %/hour.",
    ]
    return "\n".join(lines)


def _static_check(script_content: str) -> str | None:
    """Static validation only — the script is NEVER executed or imported
    here. Returns a rejection reason, or None if the script is acceptable."""
    if not script_content or not script_content.strip():
        return "script is empty"
    try:
        tree = ast.parse(script_content)
    except SyntaxError as exc:
        return f"syntax error: {exc.msg} (line {exc.lineno})"
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        for name in names:
            root = name.split(".")[0]
            if root in _FORBIDDEN_IMPORT_ROOTS:
                return (
                    f"forbidden import {name!r}: the sandboxed runner blocks "
                    "raw network/process access — use the runner-provided "
                    "fetch_url(url) chokepoint instead"
                )
    return None


def _reply(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


_REGISTER_SCHEMA = {
    "type": "object",
    "properties": {
        "request_id": {
            "type": "string",
            "description": "The data_requests row this script fulfills.",
        },
        "script_content": {
            "type": "string",
            "description": (
                "Full text of the ETL script. Statically validated (never "
                "executed here) and committed to scripts/download_<dataset>.py "
                "for the deterministic sandboxed runner."
            ),
        },
    },
    "required": ["request_id", "script_content"],
}


@tool("register_etl_script",
      "Commit your ETL script for this data request. The script is validated "
      "statically and written to scripts/ — it is NOT executed now; the "
      "deterministic sandboxed runner executes it and Data QA validates the "
      "output before the dataset enters the catalog.",
      _REGISTER_SCHEMA)
async def register_etl_script_tool(args: dict[str, Any]) -> dict[str, Any]:
    from orchestrator.ledger import ledger

    request_id = args["request_id"]
    script_content = args["script_content"]

    with ledger() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM data_requests WHERE request_id = ?",
            (request_id,)).fetchone()
        if row is None:
            return _reply(f"REJECTED: unknown request_id {request_id!r}.")
        if row["status"] not in ("pending", "building"):
            return _reply(
                f"REJECTED: request {request_id} is {row['status']!r}, not "
                "open for a script.")

        reason = _static_check(script_content)
        if reason:
            return _reply(f"REJECTED: {reason}. Fix the script and resubmit.")

        dataset_name = row["dataset_name"]
        script_name = f"download_{dataset_name}.py"
        script_path = Path(SCRIPTS_DIR) / script_name
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(script_content)

        conn.execute(
            """
            UPDATE data_requests
            SET script_path = ?, duckdb_table = ?, status = 'qa'
            WHERE request_id = ?
            """,
            (f"scripts/{script_name}", dataset_name, request_id),
        )

    return _reply(
        f"REGISTERED: script committed to scripts/{script_name}; request "
        f"{request_id} moved to 'qa'. The deterministic runner will execute "
        "it in the sandbox and Data QA will validate before catalog entry."
    )


_UNFULFILLABLE_SCHEMA = {
    "type": "object",
    "properties": {
        "request_id": {
            "type": "string",
            "description": "The data_requests row that cannot be fulfilled.",
        },
        "reason": {
            "type": "string",
            "description": (
                "Honest reason the data cannot be provided (e.g. no "
                "historical endpoint exists; forward-collection only). Never "
                "fabricate a proxy instead."
            ),
        },
    },
    "required": ["request_id", "reason"],
}


@tool("mark_request_unfulfillable",
      "Honestly mark a data request as unfulfillable, with the reason. Use "
      "this instead of EVER fabricating data or proxies.",
      _UNFULFILLABLE_SCHEMA)
async def mark_request_unfulfillable_tool(args: dict[str, Any]) -> dict[str, Any]:
    from orchestrator.ledger import ledger

    request_id = args["request_id"]
    reason = args["reason"]

    with ledger() as conn:
        row = conn.execute(
            "SELECT status FROM data_requests WHERE request_id = ?",
            (request_id,)).fetchone()
        if row is None:
            return _reply(f"REJECTED: unknown request_id {request_id!r}.")
        conn.execute(
            """
            UPDATE data_requests SET status = 'failed', failure_reason = ?
            WHERE request_id = ?
            """,
            (reason, request_id),
        )
    return _reply(
        f"RECORDED: request {request_id} marked failed — {reason}")


def build_data_agent_mcp_server():
    """In-process SDK MCP server for the Data Agent session. Tools surface as
    mcp__kubera_data__register_etl_script / ...__mark_request_unfulfillable."""
    return create_sdk_mcp_server(
        name="kubera_data",
        version="1.0.0",
        tools=[register_etl_script_tool, mark_request_unfulfillable_tool],
    )


def fulfill_data_request(
    request_id: str,
    *,
    max_turns: int = 20,
    max_budget_usd: float = 3.0,
    timeout_s: float = 1200,
) -> dict:
    """Run one Data Agent session for one pending request (design §1: one
    LLM agent per request). Returns {"request_id", "status", "script_path",
    "failure_reason", "cost_usd"}. Raises ValueError if the request does not
    exist or is not pending."""
    from orchestrator import agent_runtime
    from orchestrator.ledger import ledger

    with ledger() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM data_requests WHERE request_id = ?",
            (request_id,)).fetchone()
        if row is None:
            raise ValueError(f"unknown data request {request_id!r}")
        if row["status"] != "pending":
            raise ValueError(
                f"data request {request_id} is {row['status']!r}, not pending")
        request = dict(row)
        conn.execute(
            "UPDATE data_requests SET status = 'building' WHERE request_id = ?",
            (request_id,))

    prompt = build_data_agent_prompt(request)
    system_prompt = PROMPT_PATH.read_text()

    result = agent_runtime.run_agent_session(
        "data_agent",
        prompt,
        model=agent_runtime.MODELS["data_agent"],
        allowed_tools=list(ALLOWED_TOOLS),
        mcp_servers={"kubera_data": build_data_agent_mcp_server()},
        max_turns=max_turns,
        max_budget_usd=max_budget_usd,
        system_prompt=system_prompt,
        timeout_s=timeout_s,
    )

    with ledger() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM data_requests WHERE request_id = ?",
            (request_id,)).fetchone()
        status = row["status"]
        if status == "building":
            # The session ended without registering a script or honestly
            # failing — never leave the request silently stuck.
            detail = "; ".join(str(e) for e in (result.errors or [])) or (
                result.stop_reason or "no tool call")
            failure_reason = (
                "data agent session ended without registering a script "
                f"({detail})")
            conn.execute(
                """
                UPDATE data_requests SET status = 'failed', failure_reason = ?
                WHERE request_id = ?
                """,
                (failure_reason, request_id))
            status = "failed"
        row = conn.execute(
            "SELECT * FROM data_requests WHERE request_id = ?",
            (request_id,)).fetchone()

    return {
        "request_id": request_id,
        "status": status,
        "script_path": row["script_path"],
        "failure_reason": row["failure_reason"],
        "cost_usd": float(result.cost_usd or 0.0),
    }
