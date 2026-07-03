"""Tests for scripts/progress.py — the generated progress tracker.

Guards the derive-don't-type invariant: status comes from checkbox counts +
commit tags, and --check fails when ROADMAP's generated block drifts from reality.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("progress", ROOT / "scripts" / "progress.py")
progress = importlib.util.module_from_spec(_spec)
sys.modules["progress"] = progress  # dataclass field-type resolution needs this
_spec.loader.exec_module(progress)


def test_exit_progress_counts_checkboxes(tmp_path, monkeypatch):
    doc = tmp_path / "PHASEX_EXIT.md"
    doc.write_text(
        "# x\n- [x] done one\n- [X] done two\n- [ ] not yet\n"
        "  - [x] nested done\nsome prose - [ ] mid-line is NOT a box\n"
    )
    monkeypatch.setattr(progress, "DOCS", tmp_path)
    checked, total = progress.exit_progress("PHASEX_EXIT.md")
    # mid-line "[ ]" in prose doesn't start with '-' so the ^\s*- anchor skips it
    assert (checked, total) == (3, 4)


def test_exit_progress_absent_doc_is_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "DOCS", tmp_path)
    assert progress.exit_progress("NOPE.md") == (0, 0)
    assert progress.exit_progress(None) == (0, 0)


def test_status_is_derived_not_typed():
    assert progress.status_for(15, 15, 5) == "done"
    assert progress.status_for(3, 15, 2) == "in progress"
    assert progress.status_for(0, 0, 4) == "in progress"   # commits but no exit doc
    assert progress.status_for(0, 0, 0) == "planned"
    assert progress.status_for(14, 15, 9) == "in progress"  # one box short ≠ done


def test_done_requires_every_box():
    # The load-bearing rule: a single unchecked box blocks 'done' no matter the commits.
    assert progress.status_for(14, 15, 100) != "done"


def test_check_detects_stale_roadmap(tmp_path, monkeypatch):
    monkeypatch.setattr(progress, "ROADMAP", tmp_path / "ROADMAP.md")
    # A roadmap whose generated block is empty/missing must be flagged stale.
    (tmp_path / "ROADMAP.md").write_text("# hand intent only, no generated block\n")
    fresh = progress.build_document(tests=None)
    # generated block present in fresh, absent in file → stale
    def gen_block(s: str) -> str:
        i, j = s.find(progress.BEGIN), s.find(progress.END)
        return s[i:j] if i >= 0 and j >= 0 else ""
    assert gen_block(fresh).strip() != gen_block((tmp_path / "ROADMAP.md").read_text()).strip()


def test_build_document_roundtrips_through_markers():
    doc = progress.build_document(tests=506)
    assert progress.BEGIN in doc and progress.END in doc
    assert "## Phase intent" in doc           # hand-written intent preserved
    assert "506" in doc


def test_no_phase_tag_rule_documented():
    """Board #20: commit_count(r"\\(P3\\)") counts EVERY commit whose subject
    carries the phase tag — including tracking/regen commits about the phase.
    A (P3)-tagged roadmap-regen commit therefore bumps the commit count the
    moment it lands, making the just-regenerated ROADMAP stale and
    self-invalidating --check (observed on 990fd20; precedent bf67b16).
    The counting logic is BY DESIGN (loud STALE beats silent drift), so the
    convention must be documented durably: in the generated ROADMAP header
    (template inside scripts/progress.py) and on commit_count() itself."""
    doc = progress.build_document(tests=None)
    assert "must NOT carry a phase tag" in doc, (
        "generated ROADMAP header must carry the no-phase-tag note for "
        "tracking/regen commits"
    )
    assert "self-invalidat" in progress.commit_count.__doc__, (
        "commit_count() docstring must explain the self-reference trap"
    )
