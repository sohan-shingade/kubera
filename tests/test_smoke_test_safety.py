"""Bug-loop regression: smoke_test.py must NOT silently wipe a production ledger.

Incident: on 2026-04-24, running `python smoke_test.py` (per the bug-loop
verify-green step in CLAUDE.md) called `_reset_for_test()` which did
`LEDGER_PATH.unlink()` + `init_ledger()`, deleting a populated production
ledger and re-initializing an empty one. Recovery required reading Flint via
HTTP. Five of seven dashboard pages went 500 in the meantime.

Invariant being restored: `_reset_for_test()` must refuse to wipe a ledger
that contains data a human would consider real (any strategy row, or more
than a trivial number of signals). The opt-out is an explicit env var.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest


@pytest.fixture
def populated_ledger(tmp_path, monkeypatch):
    """Build a ledger that looks production-like — at least one strategy row."""
    db_path = tmp_path / "ledger.db"

    # `from .ledger import ledger` in orchestrator/__init__.py shadows the
    # submodule attribute, so plain `import orchestrator.ledger as x` returns
    # the function, not the module. Reach into sys.modules directly.
    import importlib
    ledger_mod = importlib.import_module("orchestrator.ledger")

    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)

    # Insert one strategy so the ledger looks "real" to the guard.
    con = sqlite3.connect(db_path)
    con.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, created_at, artifact_path) "
        "VALUES (?, ?, ?, ?, ?)",
        ("strat_test", "sig_test", "paper_trading", "2026-04-24T00:00:00Z", "/tmp/x.py"),
    )
    con.commit()
    con.close()

    # smoke_test imports its own LEDGER_PATH from orchestrator.ledger, so the
    # monkeypatch above ALSO redirects what smoke_test sees.
    return db_path


def test_reset_for_test_refuses_to_wipe_populated_ledger(populated_ledger, monkeypatch):
    """_reset_for_test() must raise (not silently unlink) when the ledger has strategies."""
    monkeypatch.delenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", raising=False)

    import smoke_test

    # Make smoke_test see the test ledger path.
    monkeypatch.setattr(smoke_test, "LEDGER_PATH", populated_ledger)

    with pytest.raises(SystemExit, match=r"refusing to wipe|destructive"):
        smoke_test._reset_for_test()

    # And critically: the file must still exist and still have the strategy.
    assert populated_ledger.exists(), \
        "_reset_for_test() unlinked the ledger despite refusing — guard is broken"
    con = sqlite3.connect(populated_ledger)
    n = con.execute("SELECT count(*) FROM strategies").fetchone()[0]
    con.close()
    assert n == 1, "strategy row was deleted — _reset_for_test() ran the unlink path"


def test_reset_for_test_allows_wipe_with_explicit_optout(populated_ledger, monkeypatch):
    """When the human sets KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST=1, the wipe proceeds."""
    monkeypatch.setenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", "1")

    import smoke_test

    monkeypatch.setattr(smoke_test, "LEDGER_PATH", populated_ledger)

    smoke_test._reset_for_test()

    assert not populated_ledger.exists(), \
        "explicit opt-out should have unlinked the ledger"


def test_reset_for_test_allows_wipe_when_ledger_empty(tmp_path, monkeypatch):
    """An empty/missing ledger is fine to 'wipe' — that's just init."""
    db_path = tmp_path / "ledger.db"
    monkeypatch.delenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", raising=False)

    import smoke_test

    monkeypatch.setattr(smoke_test, "LEDGER_PATH", db_path)

    # No exception, no harm: missing-file path is the always-safe case.
    smoke_test._reset_for_test()


def test_reset_for_test_does_not_wipe_real_firm_signals(tmp_path, monkeypatch):
    """When LEDGER_PATH is patched to a tmp dir, _reset_for_test() must NOT
    rmtree the production kubera/firm/signals or kubera/firm/archive — even
    with the destructive opt-out env var set.

    Incident on 2026-04-25: the existing test fixture monkeypatched
    smoke_test.LEDGER_PATH to a tmp dir, but the wipe loop used the
    hardcoded `ROOT / "firm" / sub`, so the tmp test wiped kubera/firm/signals
    in the real worktree. This test pins the wipe to the LEDGER_PATH's
    parent dir.
    """
    monkeypatch.setenv("KUBERA_ALLOW_DESTRUCTIVE_SMOKE_TEST", "1")

    import smoke_test
    real_signals = smoke_test.ROOT / "firm" / "signals"
    real_archive = smoke_test.ROOT / "firm" / "archive"

    # Plant marker files so we can detect a wipe.
    real_signals.mkdir(parents=True, exist_ok=True)
    real_archive.mkdir(parents=True, exist_ok=True)
    marker = real_signals / ".smoke_test_safety_marker"
    marker.write_text("must-survive")

    # Point LEDGER_PATH at a totally separate tmp dir.
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(smoke_test, "LEDGER_PATH", db_path)

    try:
        smoke_test._reset_for_test()
        assert marker.exists(), \
            "smoke_test._reset_for_test() wiped the real firm/signals while " \
            "running with a tmp LEDGER_PATH — wipe must be scoped to the " \
            "ledger's directory, not hardcoded to ROOT."
    finally:
        if marker.exists():
            marker.unlink()
