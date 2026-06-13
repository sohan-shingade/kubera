"""Research scheduler mode selection (E3) — RED-first tests per CLAUDE.md bug loop.

Covers exit box E3 (`research/mode_select.py`):
  - weighted round-robin over `research_allocation` honoring weights (OE-2: NOT
    Thompson sampling) — seeded rng yields the expected distribution over many draws
  - 0.1 floor per mode prevents starvation (a near-zero weight still gets ~floor share)
  - `variation` mode is skipped when its queue is empty (the variation queue =
    experience_store rows classified near_miss with variation_count < 5)
  - `recompute_weights` is operator-callable, applies the §3 rule
    (weight_m ∝ max(0.1, yield_30d_m), renormalized) and emits an
    `allocation_updated` event — and is NEVER invoked by select_mode

All tests use temp DBs built via orchestrator.migrations. firm/ledger.db is
NEVER touched.
"""
from __future__ import annotations

import importlib
import json
import random
import sqlite3

import pytest


MODES = ("new_hypothesis", "variation", "combination")


@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def mode_select():
    return importlib.import_module("research.mode_select")


@pytest.fixture
def conn(tmp_path, ledger_mod):
    """Fresh temp ledger (migration 10 seeds research_allocation)."""
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def _set_weights(conn, weights: dict[str, float]) -> None:
    for mode, w in weights.items():
        conn.execute(
            "UPDATE research_allocation SET weight = ? WHERE mode = ?", (w, mode)
        )
    conn.commit()


def _add_near_miss(conn, n: int) -> None:
    """Push n near_miss rows (variation_count<5) into the variation queue."""
    for i in range(n):
        conn.execute(
            "INSERT INTO experience_store (entry_id, entry_type, variation_count) "
            "VALUES (?, 'near_miss', 0)",
            (f"nm-{i}",),
        )
    conn.commit()


# ---------------------------------------------------------------------------
# Distribution: weighted round-robin honors weights given a seeded rng
# ---------------------------------------------------------------------------

def test_seeded_distribution_tracks_weights(conn, mode_select):
    # Queue non-empty so variation is eligible.
    _add_near_miss(conn, 3)
    _set_weights(conn, {"new_hypothesis": 0.5, "variation": 0.35, "combination": 0.15})
    rng = random.Random(1234)
    N = 20000
    counts = {m: 0 for m in MODES}
    for _ in range(N):
        counts[mode_select.select_mode(conn, rng)] += 1
    # Within 3 percentage points of the configured weights.
    assert abs(counts["new_hypothesis"] / N - 0.5) < 0.03
    assert abs(counts["variation"] / N - 0.35) < 0.03
    assert abs(counts["combination"] / N - 0.15) < 0.03


def test_deterministic_given_seed(conn, mode_select):
    _add_near_miss(conn, 3)
    seq1 = [mode_select.select_mode(conn, random.Random(7)) for _ in range(1)]
    rng_a = random.Random(99)
    rng_b = random.Random(99)
    draws_a = [mode_select.select_mode(conn, rng_a) for _ in range(200)]
    draws_b = [mode_select.select_mode(conn, rng_b) for _ in range(200)]
    assert draws_a == draws_b


# ---------------------------------------------------------------------------
# 0.1 floor prevents starvation
# ---------------------------------------------------------------------------

def test_floor_prevents_starvation(conn, mode_select):
    _add_near_miss(conn, 3)
    # combination starved to ~0; floor must still give it ~0.1 share.
    _set_weights(conn, {"new_hypothesis": 0.89, "variation": 0.11, "combination": 0.0})
    rng = random.Random(42)
    N = 20000
    counts = {m: 0 for m in MODES}
    for _ in range(N):
        counts[mode_select.select_mode(conn, rng)] += 1
    # combination never starves: floor 0.1 renormalized.
    assert counts["combination"] / N > 0.05


# ---------------------------------------------------------------------------
# variation skipped when its queue is empty
# ---------------------------------------------------------------------------

def test_variation_skipped_when_queue_empty(conn, mode_select):
    # No near_miss rows -> queue empty -> variation never selected.
    _set_weights(conn, {"new_hypothesis": 0.5, "variation": 0.35, "combination": 0.15})
    rng = random.Random(5)
    draws = {mode_select.select_mode(conn, rng) for _ in range(2000)}
    assert "variation" not in draws
    assert draws == {"new_hypothesis", "combination"}


def test_variation_eligible_only_below_budget(conn, mode_select):
    # near_miss rows that are fully explored (variation_count>=5) don't count.
    conn.execute(
        "INSERT INTO experience_store (entry_id, entry_type, variation_count) "
        "VALUES ('exhausted', 'near_miss', 5)"
    )
    conn.commit()
    rng = random.Random(5)
    draws = {mode_select.select_mode(conn, rng) for _ in range(2000)}
    assert "variation" not in draws


def test_queue_depth_helper(conn, mode_select):
    assert mode_select.variation_queue_depth(conn) == 0
    _add_near_miss(conn, 4)
    # one exhausted row must NOT be counted
    conn.execute(
        "INSERT INTO experience_store (entry_id, entry_type, variation_count) "
        "VALUES ('done', 'near_miss', 5)"
    )
    conn.commit()
    assert mode_select.variation_queue_depth(conn) == 4


# ---------------------------------------------------------------------------
# recompute_weights: operator-callable, emits allocation_updated event
# ---------------------------------------------------------------------------

def test_recompute_weights_applies_rule_and_floor(conn, mode_select):
    conn.execute(
        "UPDATE research_allocation SET yield_30d = ? WHERE mode = ?", (0.4, "new_hypothesis")
    )
    conn.execute(
        "UPDATE research_allocation SET yield_30d = ? WHERE mode = ?", (0.2, "variation")
    )
    conn.execute(
        "UPDATE research_allocation SET yield_30d = ? WHERE mode = ?", (0.0, "combination")
    )
    conn.commit()
    mode_select.recompute_weights(conn)
    rows = dict(
        conn.execute("SELECT mode, weight FROM research_allocation").fetchall()
    )
    # weight_m ∝ max(0.1, yield) renormalized: raw = .4,.2,.1 -> /.7
    assert abs(rows["new_hypothesis"] - 0.4 / 0.7) < 1e-9
    assert abs(rows["variation"] - 0.2 / 0.7) < 1e-9
    assert abs(rows["combination"] - 0.1 / 0.7) < 1e-9
    assert abs(sum(rows.values()) - 1.0) < 1e-9


def test_recompute_weights_emits_event(conn, mode_select):
    mode_select.recompute_weights(conn)
    row = conn.execute(
        "SELECT actor, type, payload FROM events_log WHERE type = 'allocation_updated'"
    ).fetchone()
    assert row is not None
    payload = json.loads(row["payload"])
    assert set(payload["weights"].keys()) == set(MODES)


def test_select_mode_does_not_recompute(conn, mode_select, monkeypatch):
    """Dispatch path must NEVER trigger an auto-recompute (M17)."""
    _add_near_miss(conn, 3)

    def _boom(*a, **k):
        raise AssertionError("select_mode must not call recompute_weights")

    monkeypatch.setattr(mode_select, "recompute_weights", _boom)
    mode_select.select_mode(conn, random.Random(1))
    # no allocation_updated event written by a dispatch
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM events_log WHERE type = 'allocation_updated'"
        ).fetchone()[0]
        == 0
    )
