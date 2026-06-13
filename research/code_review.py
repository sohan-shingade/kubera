"""Code Reviewer (E6, KUBERA_V2_DESIGN.md §4) — code review, NOT market review.

Runs ONLY on gauntlet survivors. Two layers:

  1. DETERMINISTIC detectors (this is the auditable, testable backbone — no model
     needed):
       - static look-ahead / leakage AST checks (negative shift, iloc[i+1],
         centered rolling windows, bfill back-propagation)
       - static data-snooping AST checks (peeking at the test period, global
         idxmax/argmax, full-series normalisation)
       - survivorship cross-ref against the point-in-time `listings` table
         (hardcoded current universe, `delisted_at IS NULL` universe filters)
       - data-dependency cross-ref against catalog `quality_notes`
         (GAP-16 hard rule: Pyth volume columns are synthetic -> AUTO FAIL)
  2. LLM review via orchestrator.agent_runtime.run_agent_session with
     prompts/code_reviewer_v1.md — the subtle, judgement calls (implementation
     <-> hypothesis match, execution-safety nuance). HERMETIC. In tests this leg
     is MOCKED at the SDK boundary; no real claude call ever runs in a test.

The six §4 checks: look-ahead bias, survivorship, implementation<->hypothesis,
data snooping, data-dependency audit, execution-safety checklist. The first,
second, fourth and fifth have deterministic detectors here; implementation<->
hypothesis and the execution-safety nuance are the LLM's job (the deterministic
layer also covers the mechanical execution-safety items).

Verdict is structured. A code-review FAILURE routes to Learn by recording a
`strategy_outcomes` row with outcome_stage='code_review_rejected' (the Analyst
lesson loop, learn/lessons.py, consumes these rows — we do NOT duplicate lesson
extraction here).

Thresholds/versions come from tables (launch_config('code_reviewer_prompt_version')),
never hardcoded.
"""
from __future__ import annotations

import ast
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from orchestrator.agent_runtime import MODELS, run_agent_session

ROOT = Path(__file__).resolve().parent.parent
PROMPT_PATH = ROOT / "prompts" / "code_reviewer_v1.md"

# Catalog sources whose `volume` column is synthetic/aggregate and excluded from
# backtests (GAP-16). The cross-ref against catalog quality_notes is preferred;
# this set is the deterministic fallback when no catalog row is present.
_SYNTHETIC_VOLUME_SOURCE_HINTS = ("pyth",)


@dataclass
class Finding:
    """One structured code-review finding."""

    category: str            # look_ahead | survivorship | data_snooping |
                             # data_dependency | leakage | execution_safety |
                             # implementation_mismatch
    severity: str            # block | warn
    message: str
    detail: str = ""
    auto_fail: bool = False  # GAP-16-style hard rule -> verdict is fail regardless
    lineno: Optional[int] = None
    source: str = "deterministic"  # deterministic | llm

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "severity": self.severity,
            "message": self.message,
            "detail": self.detail,
            "auto_fail": self.auto_fail,
            "lineno": self.lineno,
            "source": self.source,
        }


# ---------------------------------------------------------------------------
# Source helpers
# ---------------------------------------------------------------------------

def _strategy_source(strategy: dict) -> str:
    """Resolve the strategy's Python source text.

    Accepts an inline `code` field (used by the bench + tests) or a `code_path`
    / implementation.code_path pointing at a file.
    """
    if strategy.get("code"):
        return strategy["code"]
    path = strategy.get("code_path")
    if path is None:
        impl = strategy.get("implementation") or {}
        path = impl.get("code_path")
    if path:
        p = Path(path)
        if not p.is_absolute():
            p = ROOT / p
        if p.exists():
            return p.read_text()
    return ""


def _parse(source: str) -> Optional[ast.AST]:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def _strip_docstrings_and_comments(source: str) -> str:
    """Return the source with comments and docstrings removed.

    Comments are dropped via tokenize. Docstrings (module/function/class — a
    bare string-literal expression statement) are blanked. SQL/string literals
    that are actually USED (assigned, returned, passed) are preserved, because
    those describe behavior. Used for the survivorship prose-vs-behavior split.
    """
    import io
    import tokenize

    # 1. drop comments (token-level).
    try:
        toks = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError):
        toks = None
    if toks is not None:
        kept = [t for t in toks if t.type not in (tokenize.COMMENT,)]
        try:
            source = tokenize.untokenize(
                [(t.type, t.string) for t in kept]
            )
        except Exception:
            pass

    # 2. blank docstrings (bare Expr string-constant statements).
    tree = _parse(source)
    if tree is None:
        return source
    doc_lines: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body:
            first = body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                start = getattr(first, "lineno", None)
                end = getattr(first, "end_lineno", start)
                if start:
                    doc_lines.update(range(start, (end or start) + 1))
    if not doc_lines:
        return source
    lines = source.splitlines()
    out = [
        "" if (i + 1) in doc_lines else line
        for i, line in enumerate(lines)
    ]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Detector 1: look-ahead / temporal-leakage (static AST)
# ---------------------------------------------------------------------------

def detect_look_ahead(source: str) -> list[Finding]:
    """Flag constructs that read future bars relative to the decision bar.

    Catches: negative .shift(...) (pulls future rows back), positional access of
    a NEXT row (iloc[i + 1] / [i+1] indexing), centered rolling windows
    (center=True straddles the future), and method='bfill'/.bfill() (back-fills
    future observations into past gaps).
    """
    tree = _parse(source)
    findings: list[Finding] = []
    if tree is None:
        return findings

    for node in ast.walk(tree):
        # .shift(<negative>) — future row pulled backward
        if _is_method_call(node, "shift"):
            if _negative_arg(node):
                findings.append(Finding(
                    category="look_ahead", severity="block",
                    message="negative .shift() pulls a FUTURE bar into the signal",
                    detail="shift(-n) leaks future data; the no-lookahead convention shifts the HELD weight forward (+1).",
                    lineno=getattr(node, "lineno", None),
                ))
            # rolling(...).shift(0).center handled below via center kw
        # rolling(..., center=True)
        if _is_method_call(node, "rolling"):
            for kw in node.keywords:
                if kw.arg == "center" and _is_true(kw.value):
                    findings.append(Finding(
                        category="look_ahead", severity="block",
                        message="rolling(center=True) window straddles future bars",
                        detail="A centered window at bar t reads bars t+1..t+w/2 — future leakage.",
                        lineno=getattr(node, "lineno", None),
                    ))
        # .fillna(method='bfill') / .bfill()
        if _is_method_call(node, "fillna"):
            for kw in node.keywords:
                if kw.arg == "method" and _str_const(kw.value) in ("bfill", "backfill"):
                    findings.append(Finding(
                        category="look_ahead", severity="block",
                        message="fillna(method='bfill') back-propagates future values",
                        detail="bfill carries the NEXT observed value backward in time — a future leak at gap bars.",
                        lineno=getattr(node, "lineno", None),
                    ))
        if _is_method_call(node, "bfill") or _is_method_call(node, "backfill"):
            findings.append(Finding(
                category="look_ahead", severity="block",
                message=".bfill() back-propagates future values into the past",
                detail="bfill carries the NEXT observed value backward in time — a future leak at gap bars.",
                lineno=getattr(node, "lineno", None),
            ))
        # positional NEXT-row access: <subscript>[<i + positive_int>] where the
        # base looks like an iloc / positional indexer or a plain Series index.
        if isinstance(node, ast.Subscript) and _is_next_row_index(node):
            findings.append(Finding(
                category="look_ahead", severity="block",
                message="positional index of the NEXT bar (e.g. iloc[i + 1])",
                detail="Reading row i+1 while deciding at row i peeks one bar into the future.",
                lineno=getattr(node, "lineno", None),
            ))

    return _dedup(findings)


# ---------------------------------------------------------------------------
# Detector 2: data snooping / test-period peeking (static AST)
# ---------------------------------------------------------------------------

_TEST_NAME_RE = re.compile(r"\b(test|holdout|oos|out_of_sample|eval)[_a-z0-9]*", re.I)
# Series-wide reducers that, applied to the WHOLE sample, encode future info.
_GLOBAL_REDUCERS = {"idxmax", "idxmin", "argmax", "argmin"}
_NORM_REDUCERS = {"mean", "std", "median", "quantile", "min", "max"}


def detect_data_snooping(source: str) -> list[Finding]:
    """Flag peeking at the evaluation set / using global (future-aware) stats.

    Catches: a variable named like a test/holdout period being read to tune the
    signal, global idxmax/idxmin/argmax/argmin (locating the global peak needs
    hindsight), and full-series normalisation (.mean()/.std()/.quantile() on the
    whole series rather than a trailing rolling window).
    """
    tree = _parse(source)
    findings: list[Finding] = []
    if tree is None:
        return findings

    # Reducer calls lexically inside a windowed .apply(...) (rolling/expanding/ewm)
    # operate on the TRAILING window pandas hands the callable, not the full
    # series — they are causal and must not be flagged as global hindsight.
    windowed_reducers = _reducers_in_windowed_apply(tree)

    # 2a. a test/holdout-named slice used to derive a threshold/decision.
    test_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and _TEST_NAME_RE.match(tgt.id):
                    test_names.add(tgt.id)
    if test_names:
        # only a problem if the named slice is then READ (used downstream).
        used = {
            n.id for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
        }
        for name in sorted(test_names & used):
            findings.append(Finding(
                category="data_snooping", severity="block",
                message=f"signal derived from a test/holdout slice ('{name}')",
                detail="Tuning thresholds/parameters on the held-out test period is direct peeking.",
            ))

    for node in ast.walk(tree):
        # 2b. global argmax/idxmax family — but a trailing rolling/expanding/ewm
        #     window argmax (e.g. rolling(n).apply(...argmax)) is causal, not
        #     hindsight, so exempt a windowed base just like _NORM_REDUCERS (2c).
        if (
            _is_method_call(node, *_GLOBAL_REDUCERS)
            and not _has_windowed_base(node)
            and id(node) not in windowed_reducers
        ):
            findings.append(Finding(
                category="data_snooping", severity="block",
                message=f"global .{node.func.attr}() locates an extreme with full-sample hindsight",
                detail="idxmax/argmax over the whole series knows where the global peak/trough is — future info.",
                lineno=getattr(node, "lineno", None),
            ))
        # 2c. full-series normalisation: a reducer call NOT chained off a
        #     .rolling(...)/.expanding(...)/.ewm(...) (those are causal/trailing).
        if _is_method_call(node, *_NORM_REDUCERS) and not _has_windowed_base(node):
            # ignore reducers that take a non-trivial axis/over-rows argument and
            # ignore calls whose base is itself a rolling/expanding handled above.
            findings.append(Finding(
                category="leakage", severity="block",
                message=f"full-series .{node.func.attr}() normalises with future bars",
                detail="Statistics over the WHOLE series at bar t already incorporate t+1..; use a trailing rolling/expanding window.",
                lineno=getattr(node, "lineno", None),
            ))

    return _dedup(findings)


# ---------------------------------------------------------------------------
# Detector 3: survivorship cross-ref (PIT listings)
# ---------------------------------------------------------------------------

_PIT_PREDICATE_RE = re.compile(
    r"listed_at\s*<=|delisted_at\s*>|delisted_at\s+is\s+null\s+or", re.I
)
_DELISTED_NULL_ONLY_RE = re.compile(
    r"delisted_at\s+is\s+null", re.I
)
_CURRENT_UNIVERSE_RE = re.compile(
    r"\b(current|live|today|now|present|active)[_a-z0-9]*universe", re.I
)


def check_survivorship(conn, strategy: dict) -> list[Finding]:
    """Cross-ref the strategy against the point-in-time `listings` table.

    A strategy that names a CURRENT/hardcoded universe, or whose universe SQL
    keeps only `delisted_at IS NULL` (survivors), without a point-in-time
    membership predicate (`listed_at <= t AND (delisted_at IS NULL OR
    delisted_at > t)`), is flagged.
    """
    source = _strategy_source(strategy)
    findings: list[Finding] = []
    if not source:
        return findings

    # Survivorship is about what the code DOES (the universe SQL it builds), not
    # what its prose says. Docstrings/comments routinely spell out the CORRECT
    # PIT predicate as guidance; matching that would mask the real bug. Strip
    # them and match only executable source + string literals.
    code = _strip_docstrings_and_comments(source)
    has_pit = bool(_PIT_PREDICATE_RE.search(code))

    # a) hardcoded "current universe" name (constant snapshot applied to history)
    if _CURRENT_UNIVERSE_RE.search(code) and not has_pit:
        findings.append(Finding(
            category="survivorship", severity="block",
            message="hardcoded CURRENT universe with no point-in-time listings filter",
            detail="Applying today's listed markets across all history assumes every asset survived — universe-level survivorship bias. Filter via the PIT `listings` table.",
        ))

    # b) universe SQL that keeps only survivors
    if _DELISTED_NULL_ONLY_RE.search(code) and not has_pit:
        # confirm it touches the listings universe (best-effort) and isn't a PIT predicate
        if re.search(r"\blistings\b|\buniverse\b|\bmarkets?\b", code, re.I):
            findings.append(Finding(
                category="survivorship", severity="block",
                message="universe filtered to `delisted_at IS NULL` (survivors only)",
                detail="Keeping only still-listed markets drops everything delisted mid-history. Use `listed_at <= t AND (delisted_at IS NULL OR delisted_at > t)`.",
            ))

    return _dedup(findings)


# ---------------------------------------------------------------------------
# Detector 4: data-dependency audit (catalog quality_notes; Pyth volume autofail)
# ---------------------------------------------------------------------------

def _read_columns(source: str) -> set[str]:
    """Best-effort set of dataframe column names the strategy reads."""
    cols: set[str] = set()
    tree = _parse(source)
    if tree is None:
        return cols
    for node in ast.walk(tree):
        # df["col"] / row["col"]
        if isinstance(node, ast.Subscript):
            key = node.slice
            s = _str_const(key)
            if s:
                cols.add(s)
        # row.col / df.col attribute access
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            cols.add(node.attr)
    return cols


def check_data_dependency(conn, strategy: dict) -> list[Finding]:
    """Cross-ref the strategy's data dependencies against catalog quality_notes.

    GAP-16 hard rule: a strategy that reads a `volume` column from a synthetic-
    volume source (Pyth) is an AUTOMATIC fail. We prefer the catalog
    `quality_notes`/`data_catalog` table when present; otherwise fall back to the
    source-name hint set.
    """
    source = _strategy_source(strategy)
    findings: list[Finding] = []
    if not source:
        return findings

    cols = _read_columns(source)
    data_sources = [s.lower() for s in (strategy.get("data_sources") or [])]
    # also sniff a module-level DATA_SOURCE constant
    m = re.search(r"DATA_SOURCE\s*=\s*['\"]([^'\"]+)['\"]", source)
    if m:
        data_sources.append(m.group(1).lower())

    reads_volume = "volume" in cols

    # Catalog cross-ref (preferred). The catalog table may not exist yet (it
    # lives in the data layer); guard defensively.
    flagged_by_catalog = False
    catalog_notes = _catalog_quality_notes(conn, data_sources)
    for src_name, notes in catalog_notes.items():
        notes_l = (notes or "").lower()
        if reads_volume and ("synthetic" in notes_l or "backtest_excluded" in notes_l) and "volume" in notes_l:
            flagged_by_catalog = True
            findings.append(Finding(
                category="data_dependency", severity="block", auto_fail=True,
                message=f"reads `volume` from {src_name}: catalog flags it synthetic/backtest_excluded",
                detail=f"quality_notes: {notes}. GAP-16 hard rule — automatic code-review fail.",
            ))

    # Deterministic fallback: source-name hint (Pyth) + volume read.
    if reads_volume and not flagged_by_catalog:
        if any(any(h in s for h in _SYNTHETIC_VOLUME_SOURCE_HINTS) for s in data_sources):
            findings.append(Finding(
                category="data_dependency", severity="block", auto_fail=True,
                message="reads Pyth `volume` (synthetic / backtest_excluded)",
                detail="Pyth volume is a synthetic aggregate, not tradeable depth (GAP-16). Automatic code-review fail.",
            ))

    return _dedup(findings)


def _catalog_quality_notes(conn, data_sources: list[str]) -> dict[str, str]:
    """Return {source: quality_notes} from a catalog table if one exists."""
    out: dict[str, str] = {}
    if conn is None or not data_sources:
        return out
    for table in ("data_catalog", "catalog"):
        try:
            cur = conn.execute(f"SELECT source, quality_notes FROM {table}")
        except Exception:
            continue
        for src, notes in cur.fetchall():
            if src and src.lower() in data_sources:
                out[src] = notes or ""
        if out:
            break
    return out


# ---------------------------------------------------------------------------
# Deterministic aggregate
# ---------------------------------------------------------------------------

def deterministic_findings(conn, strategy: dict) -> list[Finding]:
    """Run every deterministic detector and return the combined findings."""
    source = _strategy_source(strategy)
    findings: list[Finding] = []
    findings += detect_look_ahead(source)
    findings += detect_data_snooping(source)
    findings += check_survivorship(conn, strategy)
    findings += check_data_dependency(conn, strategy)
    return findings


# ---------------------------------------------------------------------------
# Full review (deterministic + LLM)
# ---------------------------------------------------------------------------

def run_code_review(conn, strategy: dict, *, run_llm: bool = True,
                    max_budget_usd: float = 9.0) -> dict:
    """Structured code-review verdict for one gauntlet survivor.

    1. Deterministic detectors run first. Any `auto_fail` finding (e.g. Pyth
       volume, GAP-16) short-circuits to a fail — the LLM cannot override a hard
       rule. Any `block`-severity deterministic finding also forces a fail.
    2. Otherwise the LLM reviewer (run_agent_session + code_reviewer_v1.md) is
       consulted for the judgement checks; its findings merge in. The LLM call is
       hermetic and is mocked in tests.
    3. On fail, a strategy_outcomes row (outcome_stage='code_review_rejected') is
       written so the Learn module can extract a lesson.

    Returns {"strategy_id", "verdict", "findings"[], "deterministic_block",
    "llm_consulted", "prompt_version"}.
    """
    strategy_id = strategy.get("strategy_id", "unknown")
    det = deterministic_findings(conn, strategy)
    det_block = any(f.severity == "block" for f in det)
    auto_fail = any(f.auto_fail for f in det)

    findings: list[Finding] = list(det)
    llm_consulted = False

    # The LLM leg is consulted unless a deterministic hard auto-fail already
    # decides the verdict (no point spending model budget — and tests assert the
    # auto-fail short-circuit). For non-auto-fail cases we still consult the LLM
    # for the judgement checks even if a deterministic block exists, so the
    # verdict carries the model's findings too.
    if run_llm and not auto_fail:
        llm_findings = _run_llm_review(conn, strategy, max_budget_usd=max_budget_usd)
        if llm_findings is not None:
            llm_consulted = True
            findings += llm_findings

    llm_block = any(f.severity == "block" and f.source == "llm" for f in findings)
    verdict = "fail" if (det_block or auto_fail or llm_block) else "pass"

    if verdict == "fail":
        _route_failure_to_learn(conn, strategy, findings)

    return {
        "strategy_id": strategy_id,
        "verdict": verdict,
        "findings": [f.to_dict() for f in findings],
        "deterministic_block": det_block or auto_fail,
        "llm_consulted": llm_consulted,
        "prompt_version": _prompt_version(conn),
    }


def _run_llm_review(conn, strategy: dict, *, max_budget_usd: float) -> Optional[list[Finding]]:
    """Hermetic LLM review via run_agent_session + code_reviewer_v1.md.

    Returns parsed findings, or [] if the model returned nothing usable, or None
    if the call errored. MOCKED at the SDK boundary in tests — never a real
    claude call there.
    """
    system_prompt = PROMPT_PATH.read_text() if PROMPT_PATH.exists() else None
    source = _strategy_source(strategy)
    user_prompt = _build_review_prompt(strategy, source)

    result = run_agent_session(
        role="tech",
        prompt=user_prompt,
        model=MODELS.get("tech", "sonnet"),
        system_prompt=system_prompt,
        max_budget_usd=max_budget_usd,
        output_schema=_REVIEW_OUTPUT_SCHEMA,
    )
    if result is None or getattr(result, "is_error", False):
        return None

    out = getattr(result, "structured_output", None)
    if not out:
        return []
    findings: list[Finding] = []
    for item in out.get("findings", []) or []:
        findings.append(Finding(
            category=item.get("category", "implementation_mismatch"),
            severity=item.get("severity", "warn"),
            message=item.get("message", ""),
            detail=item.get("detail", ""),
            source="llm",
        ))
    # A model verdict of "fail" with no itemised findings still counts as a block.
    if out.get("verdict") == "fail" and not any(f.severity == "block" for f in findings):
        findings.append(Finding(
            category="implementation_mismatch", severity="block",
            message="LLM reviewer returned verdict=fail",
            detail=out.get("summary", ""), source="llm",
        ))
    return findings


def _build_review_prompt(strategy: dict, source: str) -> str:
    return (
        "Review this gauntlet-surviving strategy for CODE bugs (not market view). "
        "Apply the six checks: look-ahead bias, survivorship, implementation<->"
        "hypothesis match, data snooping, data-dependency audit, execution-safety "
        "checklist.\n\n"
        f"strategy_id: {strategy.get('strategy_id')}\n"
        f"hypothesis: {strategy.get('hypothesis', '(none provided)')}\n"
        f"execution_style: {strategy.get('execution_style', '(unknown)')}\n"
        f"data_sources: {strategy.get('data_sources', [])}\n\n"
        "```python\n" + source + "\n```\n"
    )


_REVIEW_OUTPUT_SCHEMA = {
    "type": "object",
    "required": ["verdict"],
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string"},
                    "severity": {"type": "string", "enum": ["block", "warn"]},
                    "message": {"type": "string"},
                    "detail": {"type": "string"},
                },
            },
        },
    },
}


def _prompt_version(conn) -> str:
    try:
        row = conn.execute(
            "SELECT value FROM launch_config WHERE config_key=?",
            ("code_reviewer_prompt_version",),
        ).fetchone()
        if row:
            return row[0]
    except Exception:
        pass
    return "v1"


def _route_failure_to_learn(conn, strategy: dict, findings: list[Finding]) -> None:
    """Record the failure as a strategy_outcomes row for the Learn module.

    We do NOT extract lessons here (learn/lessons.py owns that); we leave a
    well-formed outcome row with outcome_stage='code_review_rejected'.
    """
    now = datetime.now(timezone.utc).isoformat()
    reasons = json.dumps([
        {"category": f.category, "message": f.message} for f in findings
        if f.severity == "block"
    ])
    try:
        conn.execute(
            """
            INSERT INTO strategy_outcomes
                (outcome_id, strategy_id, outcome_stage, hypothesis,
                 strategy_family, metrics, failure_reasons, market_regime,
                 lessons_extracted, created_at)
            VALUES (?, ?, 'code_review_rejected', ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                f"out_{uuid.uuid4().hex[:12]}",
                strategy.get("strategy_id"),
                strategy.get("hypothesis"),
                strategy.get("strategy_family"),
                None,
                reasons,
                strategy.get("market_regime"),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO events_log (at, actor, type, target, payload) VALUES (?,?,?,?,?)",
            (now, "code_reviewer", "code_review_rejected",
             strategy.get("strategy_id"), reasons),
        )
        conn.commit()
    except Exception:
        # Never let a Learn-routing failure mask the verdict.
        pass


# ---------------------------------------------------------------------------
# AST helper predicates
# ---------------------------------------------------------------------------

def _is_method_call(node: ast.AST, *names: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in names
    )


def _negative_arg(call: ast.Call) -> bool:
    if not call.args:
        return False
    a = call.args[0]
    if isinstance(a, ast.UnaryOp) and isinstance(a.op, ast.USub):
        return True
    if isinstance(a, ast.Constant) and isinstance(a.value, (int, float)) and a.value < 0:
        return True
    return False


def _is_true(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


def _str_const(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    # py3.8 Index wrapper
    if isinstance(node, ast.Index):  # pragma: no cover
        return _str_const(node.value)
    return None


def _has_windowed_base(call: ast.Call) -> bool:
    """True if the reducer is chained off a rolling/expanding/ewm/groupby base
    (causal/trailing), so it's NOT a full-series reduction."""
    base = call.func.value if isinstance(call.func, ast.Attribute) else None
    while isinstance(base, ast.Call) and isinstance(base.func, ast.Attribute):
        if base.func.attr in ("rolling", "expanding", "ewm", "groupby", "resample"):
            return True
        base = base.func.value
    # also handle attribute chains like x.rolling(...).mean already covered above
    return False


def _reducers_in_windowed_apply(tree: ast.AST) -> set[int]:
    """ids of _GLOBAL_REDUCERS calls nested inside a windowed .apply(...).

    pandas' rolling/expanding/ewm `.apply(func)` hands `func` only the TRAILING
    window, so an argmax/idxmax inside that callable is causal (position of the
    extreme within the window), NOT full-sample hindsight. Collect those reducer
    calls so detect_data_snooping can exempt them, mirroring _has_windowed_base."""
    out: set[int] = set()
    for node in ast.walk(tree):
        if not (_is_method_call(node, "apply") and _has_windowed_base(node)):
            continue
        # everything lexically under the windowed .apply(...) call (args/lambda body)
        for inner in ast.walk(node):
            if inner is node:
                continue
            if _is_method_call(inner, *_GLOBAL_REDUCERS):
                out.add(id(inner))
    return out


def _is_next_row_index(node: ast.Subscript) -> bool:
    """True for <something>[i + <positive int>] indexing the NEXT row.

    Matches both `.iloc[i + 1]` and a bare `series[i + 1]` positional access.
    """
    sl = node.slice
    if isinstance(sl, ast.Index):  # pragma: no cover - py3.8
        sl = sl.value
    if not (isinstance(sl, ast.BinOp) and isinstance(sl.op, ast.Add)):
        return False
    # one side a Name (the loop index), the other a positive int constant
    left, right = sl.left, sl.right
    has_name = isinstance(left, ast.Name) or isinstance(right, ast.Name)
    pos_int = None
    for side in (left, right):
        if isinstance(side, ast.Constant) and isinstance(side.value, int) and side.value > 0:
            pos_int = side.value
    return bool(has_name and pos_int)


def _dedup(findings: list[Finding]) -> list[Finding]:
    seen: set[tuple] = set()
    out: list[Finding] = []
    for f in findings:
        key = (f.category, f.message, f.lineno)
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out
