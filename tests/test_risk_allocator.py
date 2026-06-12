"""E10 capital allocator — RED-first tests per CLAUDE.md bug loop.

Covers the 5 design rules (KUBERA_V2_DESIGN.md §4 Capital Allocator,
lines ~2275-2290):

  1. Invariant: Σ target_pct ≤ 100% AND projected margin util < 60%
     (margin threshold read from seeded risk_limits, never hardcoded).
  2. Book full → promotion request lands in 'deferred' (admission
     serialized through the allocator — kills concentration race #4).
  3. Funding floor: never fund below max(min_capital_usd, $1,500).
  4. Release (retire/demote): freed capital first tops up under-target
     LIVE strategies by yield rank, then funds best deferred (FIFO
     within rank).
  5. Every decision logged as an events_log row + capital_allocation
     row updates.

Property test: randomized promote/release sequences (fixed seed, a few
hundred ops); invariants re-checked after EVERY op.

All tests use temp DBs (tmp_path). firm/ledger.db is NEVER touched.
"""
from __future__ import annotations

import importlib
import random
import sqlite3

import pytest


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def db_path(tmp_path, monkeypatch, ledger_mod):
    """Fresh temp ledger with migrations + seeds (risk_limits populated)."""
    path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", path)
    ledger_mod.init_ledger(path=path, seed_rules=False)
    return path


@pytest.fixture
def conn(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    yield con
    con.close()


def make_allocator(conn, nav_usd=100_000.0, leverage_default=3.0):
    from risk.allocator import Allocator
    return Allocator(conn, nav_usd=nav_usd, leverage_default=leverage_default)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def live_rows(conn):
    return conn.execute(
        "SELECT * FROM capital_allocation WHERE status = 'live'"
    ).fetchall()


def row(conn, sid):
    return conn.execute(
        "SELECT * FROM capital_allocation WHERE strategy_id = ?", (sid,)
    ).fetchone()


def sum_target(conn):
    r = conn.execute(
        "SELECT COALESCE(SUM(target_pct), 0.0) FROM capital_allocation "
        "WHERE status = 'live'"
    ).fetchone()
    return r[0]


def allocator_events(conn):
    return conn.execute(
        "SELECT * FROM events_log WHERE actor = 'allocator' ORDER BY id"
    ).fetchall()


# ---------------------------------------------------------------------------
# Rule 3 — funding floor
# ---------------------------------------------------------------------------

class TestFundingFloor:
    def test_funds_at_venue_floor_when_min_capital_tiny(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        assert alloc.request_promotion("s1", min_capital_usd=200.0,
                                       yield_rank_hint=1) == "funded"
        r = row(conn, "s1")
        assert r["status"] == "live"
        assert r["allocated_usd"] == pytest.approx(1500.0)
        assert r["target_pct"] == pytest.approx(1.5)  # 1500 / 100k

    def test_funds_at_min_capital_when_above_venue_floor(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        assert alloc.request_promotion("s1", min_capital_usd=5000.0,
                                       yield_rank_hint=1) == "funded"
        r = row(conn, "s1")
        assert r["allocated_usd"] == pytest.approx(5000.0)
        assert r["target_pct"] == pytest.approx(5.0)

    def test_never_funds_below_floor(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        for i, mc in enumerate([0.0, 1.0, 1499.99, 1500.0, 9000.0]):
            sid = f"s{i}"
            if alloc.request_promotion(sid, min_capital_usd=mc,
                                       yield_rank_hint=1) == "funded":
                r = row(conn, sid)
                assert r["allocated_usd"] >= max(mc, 1500.0) - 1e-9


# ---------------------------------------------------------------------------
# Rules 1 + 2 — invariants and deferred queue
# ---------------------------------------------------------------------------

class TestInvariantsAndDeferral:
    def test_defers_when_target_pct_would_exceed_100(self, conn):
        # nav 10k, floor 1500 -> 15% per strategy; 6 fit (90%), 7th defers.
        alloc = make_allocator(conn, nav_usd=10_000.0)
        for i in range(6):
            assert alloc.request_promotion(f"s{i}", 1500.0, 1) == "funded"
        assert sum_target(conn) == pytest.approx(90.0)
        assert alloc.request_promotion("s6", 1500.0, 1) == "deferred"
        r = row(conn, "s6")
        assert r["status"] == "deferred"
        assert sum_target(conn) == pytest.approx(90.0)  # unchanged

    def test_defers_when_projected_margin_would_hit_60(self, conn):
        # leverage 1x -> projected margin == sum target_pct; 60% binds first.
        alloc = make_allocator(conn, nav_usd=10_000.0, leverage_default=1.0)
        for i in range(3):
            assert alloc.request_promotion(f"s{i}", 1500.0, 1) == "funded"
        # 45% so far; 4th would project 60% margin, not < 60 -> deferred.
        assert alloc.request_promotion("s3", 1500.0, 1) == "deferred"
        assert sum_target(conn) == pytest.approx(45.0)

    def test_margin_threshold_read_from_risk_limits(self, conn):
        # Tighten the seeded threshold; allocator must obey the table.
        conn.execute(
            "UPDATE risk_limits SET threshold = 10.0 "
            "WHERE limit_id = 'margin_utilization_max'"
        )
        conn.commit()
        alloc = make_allocator(conn, nav_usd=10_000.0, leverage_default=1.0)
        # 15% target -> 15% projected margin at 1x; >= 10% -> deferred.
        assert alloc.request_promotion("s0", 1500.0, 1) == "deferred"

    def test_repromoting_live_strategy_is_idempotent(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        assert alloc.request_promotion("s1", 2000.0, 1) == "funded"
        before = sum_target(conn)
        assert alloc.request_promotion("s1", 2000.0, 1) == "funded"
        assert sum_target(conn) == pytest.approx(before)
        assert len(live_rows(conn)) == 1


# ---------------------------------------------------------------------------
# Rule 4 — release / rebalance
# ---------------------------------------------------------------------------

class TestRelease:
    def test_invalid_reason_raises(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        alloc.request_promotion("s1", 2000.0, 1)
        with pytest.raises(ValueError):
            alloc.release("s1", reason="vibes")

    def test_release_unknown_strategy_raises(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        with pytest.raises(KeyError):
            alloc.release("ghost", reason="retire")

    def test_retire_frees_capital_and_funds_best_deferred(self, conn):
        # nav 10k -> 15% per strategy, 6 live = 90% (book full).
        alloc = make_allocator(conn, nav_usd=10_000.0)
        for i in range(6):
            assert alloc.request_promotion(f"s{i}", 1500.0, 1) == "funded"
        # Deferred queue: d1 (rank 2), d2 (rank 1, earlier), d3 (rank 1, later)
        assert alloc.request_promotion("d1", 1500.0, 2) == "deferred"
        assert alloc.request_promotion("d2", 1500.0, 1) == "deferred"
        assert alloc.request_promotion("d3", 1500.0, 1) == "deferred"

        alloc.release("s0", reason="retire")

        assert row(conn, "s0")["status"] != "live"
        assert row(conn, "s0")["target_pct"] == pytest.approx(0.0)
        # Best deferred = lowest rank, FIFO within rank -> d2 funded.
        assert row(conn, "d2")["status"] == "live"
        assert row(conn, "d3")["status"] == "deferred"
        assert row(conn, "d1")["status"] == "deferred"
        assert sum_target(conn) == pytest.approx(90.0)

    def test_fifo_within_rank(self, conn):
        alloc = make_allocator(conn, nav_usd=10_000.0)
        for i in range(6):
            alloc.request_promotion(f"s{i}", 1500.0, 1)
        alloc.request_promotion("later_but_better_rank", 1500.0, 1)
        alloc.request_promotion("even_later_same_rank", 1500.0, 1)
        alloc.release("s1", reason="demote")
        assert row(conn, "later_but_better_rank")["status"] == "live"
        assert row(conn, "even_later_same_rank")["status"] == "deferred"

    def test_freed_capital_tops_up_under_target_live_first(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        alloc.request_promotion("s1", 20_000.0, 1)   # 20%, rank 1
        alloc.request_promotion("s2", 20_000.0, 2)   # 20%, rank 2
        alloc.request_promotion("s4", 20_000.0, 3)   # 20%, to be released
        alloc.request_promotion("fill", 30_000.0, 4)  # 30% -> book at 90%
        # d1 wants 15% -> 105% > 100 -> deferred (book full).
        assert alloc.request_promotion("d1", 15_000.0, 1) == "deferred"
        conn.execute("UPDATE capital_allocation SET current_pct = 10.0 "
                     "WHERE strategy_id = 's1'")  # deficit 10
        conn.execute("UPDATE capital_allocation SET current_pct = 15.0 "
                     "WHERE strategy_id = 's2'")  # deficit 5
        conn.commit()

        alloc.release("s4", reason="demote")  # frees 20 pct-points

        # Top-ups by yield rank: s1 (rank 1) gets 10, s2 (rank 2) gets 5;
        # remaining budget 5 < d1's 15 -> d1 stays deferred even though
        # the bare invariants (70 + 15 = 85 <= 100) would now allow it:
        # freed capital is the budget, and top-ups come FIRST (rule 4).
        assert row(conn, "s1")["current_pct"] == pytest.approx(20.0)
        assert row(conn, "s2")["current_pct"] == pytest.approx(20.0)
        assert row(conn, "d1")["status"] == "deferred"

    def test_topup_priority_by_yield_rank_when_freed_scarce(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        alloc.request_promotion("worse", 20_000.0, 5)
        alloc.request_promotion("best", 20_000.0, 1)
        alloc.request_promotion("src", 8_000.0, 3)
        conn.execute("UPDATE capital_allocation SET current_pct = 10.0 "
                     "WHERE strategy_id IN ('best', 'worse')")
        conn.commit()
        alloc.release("src", reason="retire")  # frees 8 pct-points
        # best (rank 1, deficit 10) absorbs all 8 before worse sees any.
        assert row(conn, "best")["current_pct"] == pytest.approx(18.0)
        assert row(conn, "worse")["current_pct"] == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Rule 5 — every decision an event row
# ---------------------------------------------------------------------------

class TestEvents:
    def test_fund_defer_release_topup_all_logged(self, conn):
        alloc = make_allocator(conn, nav_usd=10_000.0)
        for i in range(6):
            alloc.request_promotion(f"s{i}", 1500.0, 1)
        alloc.request_promotion("d1", 1500.0, 1)
        alloc.release("s0", reason="retire")

        evs = allocator_events(conn)
        types = [e["type"] for e in evs]
        targets = [e["target"] for e in evs]
        assert types.count("allocation_funded") >= 7  # 6 + d1 on release
        assert "allocation_deferred" in types
        assert "allocation_released" in types
        assert "d1" in targets and "s0" in targets
        # one event minimum per decision
        assert len(evs) >= 9

    def test_topup_logged(self, conn):
        alloc = make_allocator(conn, nav_usd=100_000.0)
        alloc.request_promotion("s1", 20_000.0, 1)
        alloc.request_promotion("src", 10_000.0, 2)
        conn.execute("UPDATE capital_allocation SET current_pct = 12.0 "
                     "WHERE strategy_id = 's1'")
        conn.commit()
        alloc.release("src", reason="demote")
        types = [e["type"] for e in allocator_events(conn)]
        assert "allocation_topup" in types


# ---------------------------------------------------------------------------
# Property tests — randomized op sequences, invariants after EVERY op
# ---------------------------------------------------------------------------

def _check_invariants(conn, nav_usd, leverage, margin_cap, floors):
    total = sum_target(conn)
    assert total <= 100.0 + 1e-9, f"sum target_pct {total} > 100"
    projected_margin = total / leverage
    assert projected_margin < margin_cap + 1e-9, (
        f"projected margin {projected_margin} >= {margin_cap}")
    for r in live_rows(conn):
        sid = r["strategy_id"]
        floor_usd = max(floors[sid], 1500.0)
        assert r["allocated_usd"] >= floor_usd - 1e-6, (
            f"{sid} funded below floor: {r['allocated_usd']} < {floor_usd}")
        assert r["target_pct"] * nav_usd / 100.0 >= floor_usd - 1e-6


@pytest.mark.parametrize("leverage", [3.0, 1.0])
def test_property_random_op_sequence(conn, leverage):
    nav = 100_000.0
    alloc = make_allocator(conn, nav_usd=nav, leverage_default=leverage)
    margin_cap = conn.execute(
        "SELECT threshold FROM risk_limits "
        "WHERE limit_id = 'margin_utilization_max'").fetchone()[0]

    rng = random.Random(1234)
    floors = {}
    n_events_prev = 0
    sid_counter = 0

    for _ in range(300):
        live = [r["strategy_id"] for r in live_rows(conn)]
        if live and rng.random() < 0.3:
            sid = rng.choice(live)
            alloc.release(sid, reason=rng.choice(["retire", "demote"]))
        else:
            sid = f"strat_{sid_counter}"
            sid_counter += 1
            mc = rng.uniform(500.0, 30_000.0)
            floors[sid] = mc
            res = alloc.request_promotion(
                sid, min_capital_usd=mc,
                yield_rank_hint=rng.randint(1, 5))
            assert res in ("funded", "deferred")

        _check_invariants(conn, nav, leverage, margin_cap, floors)

        # every op logged at least one allocator event
        n_events = len(allocator_events(conn))
        assert n_events > n_events_prev
        n_events_prev = n_events


def test_property_deferred_eventually_funded_in_order(conn):
    """Releasing everything live must drain the deferred queue in
    rank-then-FIFO order."""
    nav = 10_000.0
    alloc = make_allocator(conn, nav_usd=nav)
    for i in range(6):
        alloc.request_promotion(f"live_{i}", 1500.0, 1)
    # 6 deferred with mixed ranks
    order_spec = [("dA", 3), ("dB", 1), ("dC", 2), ("dD", 1), ("dE", 2)]
    for sid, rank in order_spec:
        assert alloc.request_promotion(sid, 1500.0, rank) == "deferred"

    funded_order = []
    for i in range(5):
        alloc.release(f"live_{i}", reason="retire")
        for sid, _ in order_spec:
            if row(conn, sid)["status"] == "live" and sid not in funded_order:
                funded_order.append(sid)

    # rank 1 FIFO (dB, dD), then rank 2 FIFO (dC, dE), then rank 3 (dA)
    assert funded_order == ["dB", "dD", "dC", "dE", "dA"]
