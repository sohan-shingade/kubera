"""Kubera build progress — generated, never hand-typed.

Design (from 2026-06-13 tracker research): hand-written *intent* (phase goal +
which exit-criteria doc proves it) lives in PHASES below; *status* is DERIVED
from machine truth and never ticked by hand:
  - exit-criteria checkbox ratio in docs/PHASE{n}_EXIT.md  (the [x]/[ ] count)
  - commit count carrying the phase's "(P{n}...)" tag in git log
  - live test count from pytest collection

`python scripts/progress.py`          → print dashboard + regenerate docs/ROADMAP.md
`python scripts/progress.py --check`   → exit 1 if docs/ROADMAP.md is stale vs reality
                                          (rot gate: the only way to mark a phase done
                                           is to make its exit boxes actually checked)

Why generated, not hand-edited: hand-typed status rots — it drifts from the code
the moment a box is ticked optimistically. Regenerating IS the update; the file
cannot lie because every number traces to a checkbox, a commit, or a test run.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ROADMAP = DOCS / "ROADMAP.md"

# Generated-block markers in ROADMAP.md — everything between is rewritten; intent
# above the top marker is hand-written and preserved.
BEGIN = "<!-- BEGIN GENERATED: scripts/progress.py — do not edit by hand -->"
END = "<!-- END GENERATED -->"


@dataclass
class Phase:
    id: str             # "0", "1", ...
    title: str
    goal: str           # hand-written intent (stable, changes ~once per phase)
    exit_doc: str | None  # filename under docs/, or None if no exit doc yet
    tag_re: str         # regex matched against commit subjects to count phase commits


# Hand-written intent. This is the ONLY hand-maintained part and it is code
# (versioned, reviewed). Status fields are never stored here — they are derived.
PHASES: list[Phase] = [
    Phase("0", "Foundation",
          "Billing/deadman/WAL/migrations, Agent SDK boundary, coordination, "
          "spans+spend breaker, seeds, market-data backfill.",
          "PHASE0_EXIT.md", r"\(P0[\.\)]"),
    Phase("1", "Gauntlet + Risk",
          "Cost-model backtest engine, tiered statistical gauntlet (DSR), risk "
          "monitors/breakers/sizing/allocator, operator CLI, v1 calibration.",
          "PHASE1_EXIT.md", r"\(P1\)"),
    Phase("2", "Research Loop Live (paper)",
          "Researcher prompt v2 + pre-flight + AST sandbox, Code Reviewer agent "
          "w/ seeded-bug bench, HL testnet paper trading, variation, analyst.",
          "PHASE2_EXIT.md", r"\(P2\)"),
    Phase("3", "Execution Layer",
          "Order state machine + cloids, position reconciler, WS risk listener, "
          "rate-limit budget, scheduleCancel deadman, full sandbox, data agent.",
          "PHASE3_EXIT.md", r"\(P3\)"),
    Phase("4", "Learn + Registry",
          "Contrastive lesson extraction, factor registry, yield tracking, "
          "consolidation.",
          "PHASE4_EXIT.md", r"\(P4\)"),
    Phase("5", "Live Capital",
          "Pre-launch checklist green; first human-signed live strategy.",
          "PHASE5_EXIT.md", r"\(P5\)"),
]

_CHECKBOX = re.compile(r"^\s*-\s*\[([ xX])\]", re.MULTILINE)


def exit_progress(doc: str | None) -> tuple[int, int]:
    """(checked, total) exit-criteria boxes in docs/<doc>. (0,0) if absent."""
    if not doc:
        return (0, 0)
    p = DOCS / doc
    if not p.exists():
        return (0, 0)
    marks = _CHECKBOX.findall(p.read_text())
    checked = sum(1 for m in marks if m in ("x", "X"))
    return (checked, len(marks))


def commit_count(tag_re: str) -> int:
    """Commits whose subject matches the phase tag. 0 if not a git repo.

    Self-reference trap (board #20, observed on 990fd20; precedent bf67b16):
    this counts EVERY commit whose subject matches — including tracking /
    roadmap-regen commits about the phase. A regen commit tagged e.g. "(P3)"
    bumps the P3 count the moment it lands, which makes the ROADMAP it just
    regenerated stale and self-invalidates `--check`. Convention: tracking /
    regen commits must NOT carry a phase tag (subject prefix "tracking:").
    Do NOT "fix" this by excluding tracking commits here — the loud STALE is
    by design (silent drift is worse than a false alarm)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", "--pretty=%s"],
            capture_output=True, text=True, check=True, timeout=15,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        return 0
    pat = re.compile(tag_re)
    return sum(1 for line in out.splitlines() if pat.search(line))


def test_count() -> int | None:
    """Collected test count via pytest. None if pytest unavailable/errors."""
    try:
        out = subprocess.run(
            [sys.executable, "-m", "pytest", "--co", "-q", str(ROOT / "tests")],
            capture_output=True, text=True, timeout=180, cwd=str(ROOT),
        ).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"(\d+)\s+tests? collected", out)
    if m:
        return int(m.group(1))
    # pytest >=7 prints e.g. "506 tests collected in 1.23s" or a bare count line
    nums = re.findall(r"^(\d+)\s+tests?\b", out, re.MULTILINE)
    return int(nums[-1]) if nums else None


def status_for(checked: int, total: int, commits: int) -> str:
    if total and checked == total:
        return "done"
    if checked or commits:
        return "in progress"
    return "planned"


def render(tests: int | None) -> str:
    lines = [
        BEGIN,
        "",
        "## Status (derived — regenerate with `python scripts/progress.py`)",
        "",
        f"Total tests collected: **{tests if tests is not None else '?'}**",
        "",
        "| Phase | Title | Status | Exit criteria | Commits | Proof |",
        "| ----- | ----- | ------ | ------------- | ------- | ----- |",
    ]
    icon = {"done": "✅", "in progress": "🔨", "planned": "⬜"}
    for ph in PHASES:
        checked, total = exit_progress(ph.exit_doc)
        commits = commit_count(ph.tag_re)
        st = status_for(checked, total, commits)
        crit = f"{checked}/{total}" if total else "—"
        proof = f"`docs/{ph.exit_doc}`" if ph.exit_doc and (DOCS / ph.exit_doc).exists() else "—"
        lines.append(
            f"| P{ph.id} | {ph.title} | {icon[st]} {st} | {crit} | {commits} | {proof} |"
        )
    lines += [
        "",
        "Status is computed, not typed: `done` requires every exit-criteria box "
        "checked in the phase's `PHASE{n}_EXIT.md`. A box is checked only when its "
        "evidence (test, commit, run) exists. See `scripts/progress.py`.",
        "",
        END,
    ]
    return "\n".join(lines)


def intent_header() -> str:
    """Hand-written intent block (phase goals), preserved above the generated block."""
    out = [
        "# Kubera v2 — Roadmap",
        "",
        "Phased build of the autonomous quant firm. **Intent** (phase goals) is "
        "hand-written in `scripts/progress.py`; **status** is generated below from "
        "exit-criteria docs + git + tests — never hand-ticked.",
        "",
        "Full design: `KUBERA_V2_DESIGN.md` §12. Per-phase acceptance: "
        "`docs/PHASE{n}_EXIT.md`.",
        "",
        "Tracking/regen commits must NOT carry a phase tag like `(P3)` — the "
        "commit counter matches every tagged subject, so a tagged regen commit "
        "immediately re-stales the ROADMAP it regenerated (see "
        "`scripts/progress.py::commit_count`).",
        "",
        "## Phase intent",
        "",
    ]
    for ph in PHASES:
        out.append(f"- **P{ph.id} {ph.title}** — {ph.goal}")
    out.append("")
    return "\n".join(out)


def build_document(tests: int | None) -> str:
    return intent_header() + render(tests) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Kubera build progress (generated)")
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if docs/ROADMAP.md is stale vs computed reality")
    ap.add_argument("--no-tests", action="store_true",
                    help="skip pytest collection (faster; tests count shown as ?)")
    args = ap.parse_args()

    tests = None if args.no_tests else test_count()
    doc = build_document(tests)

    if args.check:
        current = ROADMAP.read_text() if ROADMAP.exists() else ""
        # Compare only the generated block, minus the volatile test-count line —
        # the gate watches STATUS drift (a phase claimed done that isn't), not the
        # live test number, which legitimately changes on every added test.
        def gen_block(s: str) -> str:
            i, j = s.find(BEGIN), s.find(END)
            block = s[i:j] if i >= 0 and j >= 0 else ""
            return "\n".join(
                ln for ln in block.splitlines()
                if not ln.startswith("Total tests collected:")
            ).strip()
        if gen_block(current) != gen_block(doc):
            print("STALE: docs/ROADMAP.md does not match reality. "
                  "Run `python scripts/progress.py` to regenerate.", file=sys.stderr)
            return 1
        print("ROADMAP.md is current.")
        return 0

    ROADMAP.write_text(doc)
    # Dashboard to stdout.
    print(render(tests).replace(BEGIN, "").replace(END, "").strip())
    print(f"\nWrote {ROADMAP.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
