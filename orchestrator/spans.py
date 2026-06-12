"""P0.7 — trace/span hierarchy (KUBERA_V2_DESIGN.md §8 OBSERVABILITY).

Hierarchical trace/span model: one trace per research cycle, one span per agent
session, and child spans per tool call. Every span row carries cost_usd /
tokens so the spend breaker (§7) and Galea's cost waterfall key off per-call
ground truth.

Design rule (§8): spans NEVER swallow. The `span()` context-manager records an
exception as status='error', closes the span, and RE-RAISES — a silent return
would break callers and hide failures from the trace tree.

Writes go through the orchestrator.ledger connection factory (WAL, busy_timeout,
foreign_keys, Row factory), resolving LEDGER_PATH at call time so monkeypatched
test paths are honored.
"""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from typing import Optional

from orchestrator import _now
from orchestrator.ledger import ledger


def _gen_span_id() -> str:
    return "span_" + uuid.uuid4().hex[:16]


def _gen_trace_id() -> str:
    return "trace_" + uuid.uuid4().hex[:16]


def _insert_span(
    span_id: str,
    trace_id: str,
    parent_span_id: Optional[str],
    operation: str,
    *,
    session_id: Optional[int] = None,
    metadata: Optional[dict] = None,
) -> None:
    with ledger() as conn:
        conn.execute(
            "INSERT INTO spans (span_id, trace_id, parent_span_id, operation, "
            "started_at, status, session_id, metadata_json) "
            "VALUES (?, ?, ?, ?, ?, 'running', ?, ?)",
            (span_id, trace_id, parent_span_id, operation, _now(),
             session_id, json.dumps(metadata) if metadata is not None else None),
        )


def start_trace(operation: str, metadata: Optional[dict] = None) -> str:
    """Open a new trace and its root span. Returns the trace_id.

    The root span (parent_span_id IS NULL) shares the trace_id namespace; child
    spans created via start_span point back at spans within the same trace.
    """
    trace_id = _gen_trace_id()
    root_span_id = _gen_span_id()
    _insert_span(root_span_id, trace_id, None, operation, metadata=metadata)
    return trace_id


def start_span(
    trace_id: str,
    operation: str,
    parent_span_id: Optional[str] = None,
    *,
    session_id: Optional[int] = None,
    metadata: Optional[dict] = None,
) -> str:
    """Open a span within `trace_id`. Returns the span_id. `parent_span_id`
    NULL means a top-level span under the trace."""
    span_id = _gen_span_id()
    _insert_span(span_id, trace_id, parent_span_id, operation,
                 session_id=session_id, metadata=metadata)
    return span_id


def end_span(
    span_id: str,
    status: str = "ok",
    cost_usd: Optional[float] = None,
    tokens_in: Optional[int] = None,
    tokens_out: Optional[int] = None,
) -> None:
    """Close a span: stamp ended_at, record status + cost + token counts."""
    with ledger() as conn:
        conn.execute(
            "UPDATE spans SET ended_at = ?, status = ?, "
            "cost_usd = COALESCE(?, cost_usd), "
            "tokens_in = COALESCE(?, tokens_in), "
            "tokens_out = COALESCE(?, tokens_out) "
            "WHERE span_id = ?",
            (_now(), status, cost_usd, tokens_in, tokens_out, span_id),
        )


@contextmanager
def span(
    trace_id: str,
    operation: str,
    parent: Optional[str] = None,
    *,
    session_id: Optional[int] = None,
    metadata: Optional[dict] = None,
):
    """Context-manager that opens a span, yields its span_id, and closes it.

    On a clean exit the span is closed status='ok'. On an exception the span is
    closed status='error' and the exception is RE-RAISED (design rule §8: spans
    never swallow).
    """
    span_id = start_span(trace_id, operation, parent_span_id=parent,
                         session_id=session_id, metadata=metadata)
    try:
        yield span_id
    except BaseException:
        end_span(span_id, status="error")
        raise
    else:
        end_span(span_id, status="ok")
