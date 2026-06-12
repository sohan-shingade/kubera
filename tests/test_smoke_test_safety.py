"""Bug-loop regression: smoke_test.py must NEVER destroy the production ledger.

Incident history:
  - 2026-04-24: running `python smoke_test.py` called `_reset_for_test()`,
    which unlinked a populated production ledger and re-initialized an empty
    one. Recovery required reading Flint over HTTP.
  - 2026-06-05: an automated agent believed it had redirected smoke_test to a
    temp ledger by monkeypatching `orchestrator.ledger.LEDGER_PATH`, then set
    KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST=1. But smoke_test did
    `from orchestrator.ledger import LEDGER_PATH` (def-time binding), so its
    copy of LEDGER_PATH never moved — and the env-var override let the wipe
    hit prod (firm/ledger.db). Same def-time-binding bug class fixed earlier
    that day in init_ledger().

Invariants being restored:
  1. smoke_test resolves the production LEDGER_PATH at CALL TIME via module
     attribute access, so monkeypatching `orchestrator.ledger.LEDGER_PATH`
     actually redirects what smoke_test sees (the regression for the binding
     bug).
  2. A bare run (`python smoke_test.py` with no env) targets a throwaway temp
     ledger and NEVER touches the production file — safe by default.
  3. If KUBERA_SMOKE_LEDGER resolves to the production ledger, smoke_test
     REFUSES, regardless of KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST. There is no
     override path to prod.
  4. Wiping a populated NON-prod ledger requires KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST
     as confirmation, and writes a timestamped backup first.
"""
from __future__ import annotations

import importlib
import os
import sqlite3
from pathlib import Path

import pytest


def _ledger_mod():
    # `from .ledger import ledger` in orchestrator/__init__.py shadows the
    # submodule attribute, so reach into sys.modules via importlib.
    return importlib.import_module("orchestrator.ledger")


def _make_populated(db_path: Path) -> None:
    """Create a ledger at db_path that looks production-like (>=1 strategy)."""
    mod = _ledger_mod()
    mod.init_ledger(path=db_path, seed_rules=False)
    con = sqlite3.connect(db_path)
    con.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, created_at, artifact_path) "
        "VALUES (?, ?, ?, ?, ?)",
        ("strat_test", "sig_test", "paper_trading", "2026-06-05T00:00:00Z", "/tmp/x.py"),
    )
    con.commit()
    con.close()


@pytest.fixture
def prodlike_ledger(tmp_path, monkeypatch):
    """A populated ledger standing in for production, wired so that
    `orchestrator.ledger.LEDGER_PATH` points at it. This is the fixture that
    makes the binding-bug regression observable: if smoke_test reads
    LEDGER_PATH at call time, it sees this path."""
    db_path = tmp_path / "prod" / "ledger.db"
    db_path.parent.mkdir(parents=True)
    monkeypatch.setattr(_ledger_mod(), "LEDGER_PATH", db_path)
    _make_populated(db_path)
    return db_path


# ---------------------------------------------------------------------------
# (a) bare run targets a temp ledger, never prod — AND smoke_test sees the
#     monkeypatched LEDGER_PATH (regression test for the def-time binding bug).
# ---------------------------------------------------------------------------
def test_bare_run_targets_temp_and_never_touches_prod(tmp_path, monkeypatch):
    monkeypatch.delenv("KUBERA_SMOKE_LEDGER", raising=False)
    monkeypatch.delenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", raising=False)

    import smoke_test
    importlib.reload(smoke_test)

    # The crux of the regression. Move the prod default to a NEW path AFTER
    # smoke_test was imported/reloaded — exactly the ordering of the 2026-06-05
    # incident (process imports smoke_test at startup, the prod path is moved
    # afterwards, and smoke_test is expected to follow). A def-time
    # `from orchestrator.ledger import LEDGER_PATH` captures the value at import
    # and ignores this later move; call-time resolution observes it.
    moved_prod = tmp_path / "moved_prod" / "ledger.db"
    moved_prod.parent.mkdir(parents=True)
    _make_populated(moved_prod)
    monkeypatch.setattr(_ledger_mod(), "LEDGER_PATH", moved_prod)

    # Snapshot the (moved) prod state before.
    before_bytes = moved_prod.read_bytes()
    before_mtime = moved_prod.stat().st_mtime_ns

    # smoke_test must see the post-import monkeypatched module attribute.
    assert smoke_test._prod_ledger_path().resolve() == moved_prod.resolve(), (
        "smoke_test did not observe orchestrator.ledger.LEDGER_PATH moved AFTER "
        "import — it captured a stale def-time copy (the binding bug that wiped "
        "prod on 2026-06-05)."
    )

    resolved = smoke_test._resolve_smoke_ledger()

    # Bare run must NOT resolve to the prod path.
    assert Path(resolved).resolve() != moved_prod.resolve(), (
        "bare run resolved to the production ledger — must use a temp ledger"
    )

    # Run the reset against the resolved temp ledger; prod must be untouched.
    smoke_test._reset_for_test(resolved)

    assert moved_prod.read_bytes() == before_bytes, "prod ledger contents changed"
    assert moved_prod.stat().st_mtime_ns == before_mtime, "prod ledger mtime changed"


# ---------------------------------------------------------------------------
# (b) KUBERA_SMOKE_LEDGER == prod path → refuses, even with the destructive
#     confirmation env set. No override path to prod.
# ---------------------------------------------------------------------------
def test_refuses_when_smoke_ledger_is_prod_even_with_override(tmp_path, monkeypatch):
    import smoke_test
    importlib.reload(smoke_test)

    # Move the prod default AFTER import (binding-bug ordering), then point
    # KUBERA_SMOKE_LEDGER straight at it. The guard must refuse even with the
    # destructive confirmation env set; a stale def-time copy would fail to
    # recognize this as prod and wipe it.
    moved_prod = tmp_path / "moved_prod" / "ledger.db"
    moved_prod.parent.mkdir(parents=True)
    _make_populated(moved_prod)
    monkeypatch.setattr(_ledger_mod(), "LEDGER_PATH", moved_prod)

    monkeypatch.setenv("KUBERA_SMOKE_LEDGER", str(moved_prod))
    monkeypatch.setenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", "1")

    before_bytes = moved_prod.read_bytes()

    with pytest.raises(SystemExit, match=r"refus|production|prod"):
        resolved = smoke_test._resolve_smoke_ledger()
        smoke_test._reset_for_test(resolved)

    assert moved_prod.exists(), "prod ledger was unlinked despite refusal"
    assert moved_prod.read_bytes() == before_bytes, "prod ledger contents changed"


def test_refuses_when_smoke_ledger_is_prod_via_symlink(tmp_path, monkeypatch):
    """realpath equality, not string equality: a symlink to prod still refuses."""
    import smoke_test
    importlib.reload(smoke_test)

    moved_prod = tmp_path / "moved_prod" / "ledger.db"
    moved_prod.parent.mkdir(parents=True)
    _make_populated(moved_prod)
    monkeypatch.setattr(_ledger_mod(), "LEDGER_PATH", moved_prod)

    link = tmp_path / "link.db"
    link.symlink_to(moved_prod)
    monkeypatch.setenv("KUBERA_SMOKE_LEDGER", str(link))
    monkeypatch.setenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", "1")

    with pytest.raises(SystemExit, match=r"refus|production|prod"):
        resolved = smoke_test._resolve_smoke_ledger()
        smoke_test._reset_for_test(resolved)

    assert moved_prod.exists()


# ---------------------------------------------------------------------------
# (c) non-prod populated + no confirm env → refuses (does not wipe).
# ---------------------------------------------------------------------------
def test_refuses_populated_nonprod_without_confirmation(prodlike_ledger, tmp_path, monkeypatch):
    other = tmp_path / "other" / "ledger.db"
    other.parent.mkdir(parents=True)
    _make_populated(other)

    monkeypatch.setenv("KUBERA_SMOKE_LEDGER", str(other))
    monkeypatch.delenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", raising=False)

    import smoke_test
    importlib.reload(smoke_test)

    with pytest.raises(SystemExit, match=r"refus|confirm|destructive|KUBERA_ALLOW"):
        resolved = smoke_test._resolve_smoke_ledger()
        smoke_test._reset_for_test(resolved)

    assert other.exists(), "non-prod populated ledger was wiped without confirmation"
    con = sqlite3.connect(other)
    n = con.execute("SELECT count(*) FROM strategies").fetchone()[0]
    con.close()
    assert n == 1


# ---------------------------------------------------------------------------
# (d) non-prod populated + confirm → backup file written, then wipe proceeds.
# ---------------------------------------------------------------------------
def test_populated_nonprod_with_confirmation_backs_up_then_wipes(prodlike_ledger, tmp_path, monkeypatch):
    other = tmp_path / "other" / "ledger.db"
    other.parent.mkdir(parents=True)
    _make_populated(other)

    monkeypatch.setenv("KUBERA_SMOKE_LEDGER", str(other))
    monkeypatch.setenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", "1")

    import smoke_test
    importlib.reload(smoke_test)

    resolved = smoke_test._resolve_smoke_ledger()
    smoke_test._reset_for_test(resolved)

    # A timestamped backup must have been written next to the original.
    backups = list(other.parent.glob(".pre_smoke_*.bak"))
    assert backups, "no .pre_smoke_<ts>.bak backup written before wipe"

    # The backup must be a valid sqlite ledger with the original strategy row.
    bcon = sqlite3.connect(backups[0])
    n = bcon.execute("SELECT count(*) FROM strategies").fetchone()[0]
    bcon.close()
    assert n == 1, "backup did not capture the pre-wipe strategy row"

    # And the live ledger was actually wiped (unlinked); main() would re-init.
    assert not other.exists(), "ledger was not wiped after confirmed reset"


# ---------------------------------------------------------------------------
# Firm-dir scoping: wipe of signals/archive is scoped to the resolved ledger's
# parent, never the real production firm tree.
# ---------------------------------------------------------------------------
def test_reset_does_not_wipe_real_firm_signals(tmp_path, monkeypatch):
    monkeypatch.delenv("KUBERA_SMOKE_LEDGER", raising=False)
    monkeypatch.delenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", raising=False)

    import smoke_test
    importlib.reload(smoke_test)

    real_signals = smoke_test.ROOT / "firm" / "signals"
    real_signals.mkdir(parents=True, exist_ok=True)
    marker = real_signals / ".smoke_test_safety_marker"
    marker.write_text("must-survive")

    db_path = tmp_path / "ledger.db"
    try:
        smoke_test._reset_for_test(db_path)
        assert marker.exists(), (
            "smoke_test._reset_for_test wiped the real firm/signals while running "
            "against a tmp ledger — wipe must be scoped to the ledger's dir."
        )
    finally:
        if marker.exists():
            marker.unlink()
