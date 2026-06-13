"""Dynamic research-context assembly (KUBERA_V2_DESIGN.md §3).

``build_dynamic_context`` assembles the per-call *user* message for a researcher
session — the dynamic half of the v2 prompt (the static half is
``prompts/researcher_v2.md``, owned by E1). It fills the placeholders that file
exposes, all of which are produced here:

    {mode_section}          mode-specific block (new / variation / combination)
    {gauntlet_calibration}  research.calibration.build_calibration_context
    {formatted_lessons}     K=5 x 3-layer lessons (learn.lessons retrieval)
    {formatted_forbidden}   top forbidden directions by failure_count
    {factor_registry_summary}   active factors already in the registry
    {market_awareness_block}    regime + Fear&Greed snapshot
    {capital_constraints}   capacity-aware design constraints

Everything is table-driven (gauntlet_results, forbidden_directions,
factor_registry, factor_correlations, capital_allocation/risk_limits). No live
claude call is made here.

Lesson retrieval contract (learn/lessons.py, owned by E10 — see §6 / §3 "How
Lessons Reach the Researcher"):

    get_lessons_for_prompt(conn) -> dict[str, list[dict]]

mapping each of the three layers ("structural_pattern", "implementation_hazard",
"regime_condition") to a ranked (importance DESC, temporal_score DESC) list of
lesson dicts with at least: lesson_id, confidence, evidence_count, observation,
prescription. This module imports that function lazily and degrades gracefully
(renders a "no lessons yet" notice) if the module/function is not yet present,
so E2 does not hard-block on E10.
"""
from __future__ import annotations

import sqlite3

from research.calibration import build_calibration_context

# K per the §3 spec (top-5 lessons per layer).
_LESSON_K = 5
# top forbidden directions surfaced to the researcher.
_FORBIDDEN_TOP = 10

_LAYER_ORDER = (
    "structural_pattern",
    "implementation_hazard",
    "regime_condition",
)

_MODES = {"new", "variation", "combination"}


# ---------------------------------------------------------------------------
# Lesson retrieval (depends on learn.lessons; documented contract above)
# ---------------------------------------------------------------------------

def get_lessons_for_prompt(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """Thin indirection over learn.lessons.get_lessons_for_prompt.

    Imported lazily so this module loads even before E10 lands. Tests patch
    this name at the SDK/retrieval boundary (no real claude call). Returns an
    empty mapping if the retrieval module/function is not yet available.
    """
    try:
        from learn.lessons import get_lessons_for_prompt as _impl  # type: ignore
    except (ImportError, AttributeError):
        return {}
    return _impl(conn)


# ---------------------------------------------------------------------------
# Block builders
# ---------------------------------------------------------------------------

def _format_lessons(conn: sqlite3.Connection) -> str:
    by_layer = get_lessons_for_prompt(conn) or {}
    blocks: list[str] = []
    for layer in _LAYER_ORDER:
        lessons = (by_layer.get(layer) or [])[:_LESSON_K]
        if not lessons:
            continue
        rendered = [f'<lessons type="{layer}">']
        for les in lessons:
            lid = les.get("lesson_id", "LP-???")
            conf = les.get("confidence", "?")
            ev = les.get("evidence_count", "?")
            obs = (les.get("observation") or "").strip()
            pres = (les.get("prescription") or "").strip()
            rendered.append(f"{lid} [{conf}, {ev} strategies]: {obs}")
            if pres:
                rendered.append(f"  PRESCRIPTION: {pres}")
        rendered.append("</lessons>")
        blocks.append("\n".join(rendered))
    if not blocks:
        return "(No lessons extracted yet — early in the research run.)"
    return "\n\n".join(blocks)


def _format_forbidden(conn: sqlite3.Connection) -> str:
    rows = conn.execute(
        """
        SELECT direction_id, description, reason, failure_count
        FROM forbidden_directions
        WHERE status = 'active'
        ORDER BY failure_count DESC, last_attempt DESC
        LIMIT ?
        """,
        (_FORBIDDEN_TOP,),
    ).fetchall()
    if not rows:
        return "(No forbidden directions recorded yet.)"
    lines = ["## Forbidden Directions (do NOT attempt these)"]
    for r in rows:
        cnt = r["failure_count"]
        lines.append(
            f"- {r['description']} — {r['reason']} "
            f"(failed {cnt}x)"
        )
    return "\n".join(lines)


def _factor_registry_summary(conn: sqlite3.Connection) -> str:
    rows = conn.execute(
        """
        SELECT factor_id, name, category, ic_oos, sharpe_oos
        FROM factor_registry
        WHERE status = 'active'
        ORDER BY sharpe_oos DESC
        """
    ).fetchall()
    if not rows:
        return "## Factor Registry\n(Empty — no factors registered yet.)"
    lines = ["## Factor Registry (already exists — avoid duplication)"]
    for r in rows:
        ic = r["ic_oos"]
        sh = r["sharpe_oos"]
        ic_str = f"{ic:.3f}" if ic is not None else "n/a"
        sh_str = f"{sh:.2f}" if sh is not None else "n/a"
        lines.append(
            f"- {r['factor_id']} {r['name']} [{r['category']}] "
            f"IC_oos={ic_str} Sharpe_oos={sh_str}"
        )
    return "\n".join(lines)


def _market_awareness_block(conn: sqlite3.Connection) -> str:
    """Regime + Fear&Greed snapshot.

    No regime/sentiment table exists in the Phase-2 schema, so this renders a
    clearly-labeled NEUTRAL DEFAULT rather than fabricating numbers. When a
    regime/sentiment source lands, populate it here (contract: a single latest
    row with trend, vol_percentile, fear_greed, fear_greed_z_30d).
    """
    return (
        "## Current Market Context\n"
        "Regime: NEUTRAL DEFAULT — no live regime/sentiment feed wired yet "
        "(trend/vol unavailable).\n"
        "Fear & Greed: NEUTRAL DEFAULT — no live snapshot available.\n"
        "Implications: treat market state as unknown; design strategies robust "
        "across regimes rather than betting on a current one."
    )


def _capital_constraints(conn: sqlite3.Connection) -> str:
    """Capacity-aware design block (§3 Capacity-Aware Strategy Design).

    The launch per-strategy floor is read from risk_limits when present
    (venue_funding_floor_usd), else falls back to the design's labeled range.
    """
    floor_row = conn.execute(
        "SELECT threshold FROM risk_limits WHERE limit_id = 'venue_funding_floor_usd'"
    ).fetchone()
    floor = float(floor_row[0]) if floor_row else None
    floor_line = (
        f"Effective capital per strategy at launch: ~${floor:,.0f} "
        "(venue floor: rebalance deltas must clear the $10 min order)"
        if floor is not None
        else "Effective capital per strategy at launch: ~$1,500-2,500 "
        "(venue floor: rebalance deltas must clear the $10 min order)"
    )
    return (
        "## Capital Constraints\n"
        f"{floor_line}\n"
        "Design for small-scale profitability:\n"
        "- LOW TURNOVER (fewer trades = less cost drag)\n"
        "- LARGER HOLDING PERIODS (hours to days, not minutes)\n"
        "- TIGHT-SPREAD MARKETS (SOL-PERP, BTC-PERP — not altcoins)\n"
        "- Report min_capital_usd and execution_style in submission"
    )


# ---------------------------------------------------------------------------
# Mode sections
# ---------------------------------------------------------------------------

def _mode_section_new(conn: sqlite3.Connection) -> str:
    return (
        "You are generating a NEW strategy hypothesis from scratch.\n\n"
        "Focus on strategies that:\n"
        "1. Survive 3x transaction costs (most failures)\n"
        "2. Work in >= 2 regime types\n"
        "3. Are profitable at launch capital\n"
        "4. Use available data. Flag missing data in data_requests."
    )


def _mode_section_variation(
    conn: sqlite3.Connection, source_strategy_id: str | None
) -> str:
    if not source_strategy_id:
        raise ValueError("variation mode requires source_strategy_id")
    row = conn.execute(
        """
        SELECT strategy_id, oos_sharpe, mandatory_passed, quality_passed,
               nearest_miss, nearest_margin
        FROM gauntlet_results
        WHERE strategy_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (source_strategy_id,),
    ).fetchone()
    lines = [
        "You are VARYING an existing near-miss strategy to fix its specific "
        "failure.",
        "",
        f"Source strategy: {source_strategy_id}",
    ]
    if row is None:
        lines.append(
            "(No gauntlet result found for the source strategy — inspect its "
            "artifact before varying.)"
        )
        return "\n".join(lines)

    failed_test = row["nearest_miss"]
    margin = row["nearest_margin"]
    sharpe = row["oos_sharpe"]
    lines.append(
        f"Gauntlet results: mandatory {row['mandatory_passed']}/5, "
        f"quality {row['quality_passed']}/3 (near-miss)."
    )
    if sharpe is not None:
        lines.append(f"OOS Sharpe: {sharpe:.2f}")
    if failed_test is not None:
        margin_str = f"{margin:+.2f}" if margin is not None else "n/a"
        lines.append(
            f"FAILED: {failed_test} (nearest miss by margin {margin_str})"
        )
    lines.append("")
    lines.append(
        "Your task: Fix ONLY the failure mode. Do NOT change the core "
        "hypothesis."
    )
    lines.append(_variation_suggestions(failed_test))
    return "\n".join(lines)


def _variation_suggestions(failed_test: str | None) -> str:
    table = {
        "cost_sensitivity": "Reduce turnover (fewer trades, longer holds).",
        "regime_robustness": "Add a regime filter so the signal only acts in "
        "favorable terciles.",
        "stationarity": "Use returns, not price levels, for the signal.",
        "profit_factor": "Tighten entry/stop to lift average win vs loss.",
    }
    sugg = table.get(failed_test or "", "Inspect the failed test and target it "
                     "directly without altering the hypothesis.")
    return f"Suggested approach for {failed_test or 'the failure'}: {sugg}"


def _mode_section_combination(
    conn: sqlite3.Connection, factor_ids: list[str] | None
) -> str:
    if not factor_ids or len(factor_ids) < 2:
        raise ValueError("combination mode requires >= 2 factor_ids")
    placeholders = ",".join("?" for _ in factor_ids)
    facs = conn.execute(
        f"""
        SELECT factor_id, name, category, sharpe_oos
        FROM factor_registry
        WHERE factor_id IN ({placeholders})
        """,
        tuple(factor_ids),
    ).fetchall()
    by_id = {r["factor_id"]: r for r in facs}

    lines = [
        "You are COMBINING 2+ existing uncorrelated factors into a composite "
        "strategy.",
        "",
        "Candidate factors:",
    ]
    for fid in factor_ids:
        r = by_id.get(fid)
        if r is None:
            lines.append(f"- {fid} (not found in factor_registry)")
        else:
            sh = r["sharpe_oos"]
            sh_str = f"{sh:.2f}" if sh is not None else "n/a"
            lines.append(
                f"- {r['factor_id']} {r['name']} [{r['category']}] "
                f"Sharpe_oos={sh_str}"
            )

    # pairwise correlations (corr < 0.3 = good for combination).
    lines.append("")
    lines.append("Pairwise correlations (below 0.3 = good for combination):")
    for i in range(len(factor_ids)):
        for j in range(i + 1, len(factor_ids)):
            a, b = factor_ids[i], factor_ids[j]
            corr = _pair_corr(conn, a, b)
            corr_str = f"{corr:.2f}" if corr is not None else "unknown"
            lines.append(f"- {a} x {b}: {corr_str}")
    lines.append("")
    lines.append(
        "Your task: Build a strategy that uses BOTH signals (averaging, "
        "conditional entry/exit, or regime-switching)."
    )
    return "\n".join(lines)


def _pair_corr(conn: sqlite3.Connection, a: str, b: str) -> float | None:
    row = conn.execute(
        """
        SELECT correlation FROM factor_correlations
        WHERE (factor_a = ? AND factor_b = ?)
           OR (factor_a = ? AND factor_b = ?)
        ORDER BY computed_at DESC
        LIMIT 1
        """,
        (a, b, b, a),
    ).fetchone()
    return None if row is None else float(row[0])


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def build_dynamic_context(
    conn: sqlite3.Connection,
    mode: str,
    source_strategy_id: str | None = None,
    factor_ids: list[str] | None = None,
) -> str:
    """Assemble the dynamic user message for a researcher session.

    ``mode`` is one of {"new", "variation", "combination"}. Returns the fully
    rendered context with every placeholder filled (no raw ``{...}`` survives).
    """
    if mode not in _MODES:
        raise ValueError(f"unknown research mode {mode!r} (expected {_MODES})")

    if mode == "new":
        mode_section = _mode_section_new(conn)
    elif mode == "variation":
        mode_section = _mode_section_variation(conn, source_strategy_id)
    else:
        mode_section = _mode_section_combination(conn, factor_ids)

    blocks = {
        "mode_section": mode_section,
        "gauntlet_calibration": build_calibration_context(conn),
        "formatted_lessons": _format_lessons(conn),
        "formatted_forbidden": _format_forbidden(conn),
        "factor_registry_summary": _factor_registry_summary(conn),
        "market_awareness_block": _market_awareness_block(conn),
        "capital_constraints": _capital_constraints(conn),
    }

    # Assemble in the §3 Mode-Specific Prompt ordering. The static prompt
    # (prompts/researcher_v2.md) consumes the same placeholder names; assembling
    # here keeps a single source of the dynamic half.
    return "\n\n".join(
        [
            blocks["mode_section"],
            blocks["market_awareness_block"],
            blocks["formatted_lessons"],
            blocks["formatted_forbidden"],
            blocks["gauntlet_calibration"],
            blocks["factor_registry_summary"],
            blocks["capital_constraints"],
        ]
    )
