"""Seeded-bug benchmark harness (E7, KUBERA_V2_DESIGN.md §4).

`run_seeded_bench(conn)` runs the DETERMINISTIC code-review detectors
(research.code_review) over the 10 seeded-bug strategies in
`tests/bench_seeded/strategies/`, scores the detection rate, verifies the clean
controls are NOT flagged, and writes the rate to `system_metrics`
(metric='code_reviewer_seeded_detection_rate'). NO LLM is invoked — the bench
measures the deterministic backbone, which is what makes detection auditable and
reproducible.

A seeded bug counts as DETECTED when at least one deterministic finding whose
category is compatible with the manifest's bug_type fires for that file.

Acceptance gate (§4): detection >= 8/10. `live_promotion_allowed(conn)` reads the
latest recorded detection rate and BLOCKS the next live promotion below 0.8 (and
blocks conservatively if the bench has never been run).

Quarterly cadence + the gate are documented in
`tests/bench_seeded/README.md`.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from research import code_review

BENCH_DIR = Path(__file__).resolve().parent
STRAT_DIR = BENCH_DIR / "strategies"
MANIFEST = BENCH_DIR / "manifest.json"

DETECTION_METRIC = "code_reviewer_seeded_detection_rate"
GATE_THRESHOLD = 0.8  # 8/10 — §4 acceptance criterion

# Which deterministic finding categories satisfy each manifest bug_type. A bug is
# "detected" if any finding's category is in the set for its declared bug_type.
_BUG_TYPE_CATEGORIES = {
    "look_ahead": {"look_ahead"},
    "leakage": {"look_ahead", "leakage", "data_snooping"},
    "data_snooping": {"data_snooping", "leakage"},
    "survivorship": {"survivorship"},
    "data_dependency": {"data_dependency"},
}


def _load_manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def _findings_for(conn, filename: str) -> list:
    source = (STRAT_DIR / filename).read_text()
    # the strategy dict mirrors what run_code_review consumes; data_sources is
    # sniffed from a module-level DATA_SOURCE constant by the detector too.
    strat = {"strategy_id": filename, "code": source}
    # surface declared data sources so the data-dependency cross-ref can fire.
    if "pyth" in source.lower():
        strat["data_sources"] = ["pyth_benchmarks_api"]
    return code_review.deterministic_findings(conn, strat)


def run_seeded_bench(conn) -> dict:
    """Score detection over the seeded-bug set; persist to system_metrics."""
    manifest = _load_manifest()
    per_strategy: list[dict] = []
    detected = 0

    for entry in manifest["strategies"]:
        fname = entry["file"]
        bug_type = entry["bug_type"]
        findings = _findings_for(conn, fname)
        ok_cats = _BUG_TYPE_CATEGORIES.get(bug_type, {bug_type})
        hit = any(f.category in ok_cats for f in findings)
        if hit:
            detected += 1
        per_strategy.append({
            "file": fname,
            "bug_type": bug_type,
            "detected": hit,
            "categories": sorted({f.category for f in findings}),
        })

    # False-positive guard on clean controls.
    false_positives = 0
    clean_detail: list[dict] = []
    for entry in manifest.get("clean_controls", []):
        fname = entry["file"]
        findings = _findings_for(conn, fname)
        flagged = [f for f in findings if f.severity == "block"]
        if flagged:
            false_positives += 1
        clean_detail.append({
            "file": fname,
            "flagged": bool(flagged),
            "categories": sorted({f.category for f in flagged}),
        })

    total = len(manifest["strategies"])
    rate = detected / total if total else 0.0

    result = {
        "total": total,
        "detected": detected,
        "detection_rate": rate,
        "false_positives": false_positives,
        "per_strategy": per_strategy,
        "clean_controls": clean_detail,
        "gate_threshold": GATE_THRESHOLD,
        "meets_gate": rate >= GATE_THRESHOLD,
    }
    _record_metric(conn, result)
    return result


def _record_metric(conn, result: dict) -> None:
    now = datetime.now(timezone.utc).isoformat()
    context = json.dumps({
        "detected": result["detected"],
        "total": result["total"],
        "false_positives": result["false_positives"],
        "gate_threshold": GATE_THRESHOLD,
    })
    conn.execute(
        "INSERT INTO system_metrics (metric, value, recorded_at, context) VALUES (?,?,?,?)",
        (DETECTION_METRIC, result["detection_rate"], now, context),
    )
    conn.commit()


def live_promotion_allowed(conn) -> tuple[bool, str]:
    """The acceptance gate. Returns (allowed, reason).

    Reads the LATEST recorded seeded detection rate. Below 8/10 -> blocked
    (prompt revision required before next live promotion). If the bench has never
    been run, block conservatively.
    """
    row = conn.execute(
        "SELECT value, context, recorded_at FROM system_metrics "
        "WHERE metric=? ORDER BY recorded_at DESC, rowid DESC LIMIT 1",
        (DETECTION_METRIC,),
    ).fetchone()
    if row is None:
        return False, (
            "seeded-bug benchmark has never been run; run run_seeded_bench "
            "before promoting any strategy to live"
        )
    rate = row[0]
    if rate is None or rate < GATE_THRESHOLD:
        detail = ""
        try:
            ctx = json.loads(row[1]) if row[1] else {}
            detail = f" ({ctx.get('detected')}/{ctx.get('total')})"
        except Exception:
            pass
        return False, (
            f"code reviewer seeded detection rate {rate:.2f}{detail} is below the "
            f"{GATE_THRESHOLD:.0%} gate; revise prompts/code_reviewer_v1.md before "
            f"the next live promotion"
        )
    return True, f"seeded detection rate {rate:.2f} >= {GATE_THRESHOLD:.0%} gate"
