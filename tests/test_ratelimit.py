"""Tests for execution.ratelimit — HL rate-limit budget manager (P3-RLB).

Bug loop: RED first — execution/ratelimit.py does not exist yet. Covers
KUBERA_V2_DESIGN.md §2b "Rate-Limit Budget Manager" (audit C7):

  - base_budget = 10,000 initial buffer + 1 request per 1 USDC of cumulative
    trading volume.
  - cancel_budget = min(base_budget + 100_000, 2 * base_budget); the gap
    between cancel_budget and base_budget is the RESERVE, exclusively for
    breaker/deadman actions via reserve_spend() — normal spend() must be
    structurally unable to touch it (a hard cap at base_budget, not shared
    counters).
  - market-data pulls (bucket="info") never touch the trading budget.
  - 50% burn-rate alert fires once per crossing via the existing
    orchestrator.alerts.alert path.
  - persistence: one row per (sub)account, survives reload (crash safety —
    this is a financial system, budgets must not reset to zero on restart
    and silently blow through HL's real limit).

Migration ownership: orchestrator/migrations.py belongs to exec-core (P3-MIG,
task #2), so this module owns its own idempotent CREATE TABLE
(apply_schema()) rather than editing their file; tests build ledgers with a
plain sqlite3 connection + apply_schema(), not orchestrator.ledger.
"""
from __future__ import annotations

import sqlite3

import pytest


@pytest.fixture(autouse=True)
def _mute_alerts(monkeypatch):
    """Never page a real channel from these tests; alert-assertion tests
    re-monkeypatch ratelimit.alert with their own capture."""
    import execution.ratelimit as ratelimit

    monkeypatch.setattr(ratelimit, "alert", lambda sev, title, body: None)


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    yield c
    c.close()


# ---------------------------------------------------------------------------
# base_budget / cancel_budget — pure quota math
# ---------------------------------------------------------------------------

def test_base_budget_is_initial_buffer_with_no_volume():
    from execution.ratelimit import base_budget

    assert base_budget(0.0) == 10_000


def test_base_budget_grows_one_per_usdc_volume_floored():
    from execution.ratelimit import base_budget

    assert base_budget(2500.7) == 12_500
    assert base_budget(1.0) == 10_001


def test_cancel_budget_small_account_uses_plus_100k():
    from execution.ratelimit import cancel_budget

    # base=10_000: min(10_000+100_000, 2*10_000) = min(110_000, 20_000) = 20_000
    assert cancel_budget(10_000) == 20_000


def test_cancel_budget_large_account_uses_double():
    from execution.ratelimit import cancel_budget

    # base=200_000: min(300_000, 400_000) = 300_000
    assert cancel_budget(200_000) == 300_000


# ---------------------------------------------------------------------------
# AccountBudget — in-memory quota accounting
# ---------------------------------------------------------------------------

def test_reserve_capacity_is_gap_between_cancel_and_base_budget():
    from execution.ratelimit import AccountBudget

    b = AccountBudget(account="0xabc")
    assert b.base_budget == 10_000
    assert b.cancel_budget == 20_000
    assert b.reserve_capacity == 10_000


def test_record_volume_increases_base_budget():
    from execution.ratelimit import AccountBudget

    b = AccountBudget(account="0xabc")
    b.record_volume(5_000.0)
    assert b.base_budget == 15_000


def test_record_volume_rejects_negative():
    from execution.ratelimit import AccountBudget

    b = AccountBudget(account="0xabc")
    with pytest.raises(ValueError):
        b.record_volume(-1.0)


def test_spend_increments_requests_spent():
    from execution.ratelimit import AccountBudget

    b = AccountBudget(account="0xabc")
    b.spend(3)
    assert b.requests_spent == 3


def test_spend_raises_when_exceeding_base_budget_and_does_not_partially_apply():
    from execution.ratelimit import AccountBudget, TradingBudgetExhausted

    b = AccountBudget(account="0xabc")
    b.spend(9_999)
    with pytest.raises(TradingBudgetExhausted):
        b.spend(2)  # would be 10_001 > base_budget of 10_000
    assert b.requests_spent == 9_999  # rejected spend left no partial trace


def test_spend_never_dips_into_reserve():
    """Exhausting the normal budget must not silently draw from the reserve
    cancel headroom — that's the whole point of separating the two."""
    from execution.ratelimit import AccountBudget, TradingBudgetExhausted

    b = AccountBudget(account="0xabc")
    b.spend(10_000)  # exactly exhausts base_budget
    with pytest.raises(TradingBudgetExhausted):
        b.spend(1)
    assert b.reserve_spent == 0


def test_spend_bucket_info_never_touches_trading_budget():
    from execution.ratelimit import AccountBudget

    b = AccountBudget(account="0xabc")
    b.spend(50_000, bucket="info")  # far more than base_budget=10_000
    assert b.requests_spent == 0
    assert b.info_requests == 50_000


# ---------------------------------------------------------------------------
# reserve_spend — structurally isolated from spend()
# ---------------------------------------------------------------------------

def test_reserve_spend_works_even_when_normal_budget_is_fully_exhausted():
    from execution.ratelimit import AccountBudget, TradingBudgetExhausted

    b = AccountBudget(account="0xabc")
    b.spend(10_000)
    with pytest.raises(TradingBudgetExhausted):
        b.spend(1)
    # Reserve is a separate pool — the deadman must still be able to cancel.
    b.reserve_spend(500, kind="cancel")
    assert b.reserve_spent == 500


def test_reserve_spend_raises_when_reserve_exhausted():
    from execution.ratelimit import AccountBudget, ReserveExhausted

    b = AccountBudget(account="0xabc")
    b.reserve_spend(10_000)  # exactly exhausts reserve_capacity (10_000)
    with pytest.raises(ReserveExhausted):
        b.reserve_spend(1)


# ---------------------------------------------------------------------------
# 50% burn-rate alert
# ---------------------------------------------------------------------------

def test_burn_rate_alert_fires_at_50_percent(monkeypatch):
    import execution.ratelimit as ratelimit
    from execution.ratelimit import AccountBudget

    calls = []
    monkeypatch.setattr(ratelimit, "alert", lambda sev, title, body: calls.append((sev, title, body)))

    b = AccountBudget(account="0xabc")
    b.spend(5_000)  # exactly 50% of base_budget=10_000
    assert len(calls) == 1
    assert calls[0][0] == "warning"


def test_burn_rate_below_threshold_no_alert(monkeypatch):
    import execution.ratelimit as ratelimit
    from execution.ratelimit import AccountBudget

    calls = []
    monkeypatch.setattr(ratelimit, "alert", lambda sev, title, body: calls.append((sev, title, body)))

    b = AccountBudget(account="0xabc")
    b.spend(4_999)
    assert calls == []


def test_burn_rate_alert_fires_only_once_per_crossing(monkeypatch):
    import execution.ratelimit as ratelimit
    from execution.ratelimit import AccountBudget

    calls = []
    monkeypatch.setattr(ratelimit, "alert", lambda sev, title, body: calls.append((sev, title, body)))

    b = AccountBudget(account="0xabc")
    b.spend(5_000)
    b.spend(1_000)
    assert len(calls) == 1


def test_burn_rate_alert_does_not_fire_for_reserve_spend(monkeypatch):
    """Reserve spend is the deadman's headroom, not normal burn — alerting
    on it would just be noise during the exact moment it's needed."""
    import execution.ratelimit as ratelimit
    from execution.ratelimit import AccountBudget

    calls = []
    monkeypatch.setattr(ratelimit, "alert", lambda sev, title, body: calls.append((sev, title, body)))

    b = AccountBudget(account="0xabc")
    b.reserve_spend(9_000)
    assert calls == []


# ---------------------------------------------------------------------------
# apply_schema — idempotent, exec-core wires this into orchestrator/migrations.py
# ---------------------------------------------------------------------------

def test_apply_schema_is_idempotent(conn):
    from execution.ratelimit import apply_schema

    apply_schema(conn)
    apply_schema(conn)  # must not raise
    cols = {row[1] for row in conn.execute("PRAGMA table_info(rate_limit_budget)")}
    assert {"account", "requests_spent", "reserve_spent", "volume_earned_usd",
            "info_requests", "alerted"} <= cols


# ---------------------------------------------------------------------------
# RateLimitStore — persistence round-trip
# ---------------------------------------------------------------------------

def test_store_load_missing_account_returns_fresh_budget(conn):
    from execution.ratelimit import RateLimitStore

    store = RateLimitStore(conn)
    b = store.load("0xnew")
    assert b.account == "0xnew"
    assert b.requests_spent == 0
    assert b.base_budget == 10_000


def test_store_save_and_reload_roundtrip(conn):
    from execution.ratelimit import AccountBudget, RateLimitStore

    store = RateLimitStore(conn)
    b = AccountBudget(account="0xabc")
    b.record_volume(2_000.0)
    b.spend(100)
    b.reserve_spend(50)
    store.save(b)

    reloaded = store.load("0xabc")
    assert reloaded.volume_earned_usd == 2_000.0
    assert reloaded.requests_spent == 100
    assert reloaded.reserve_spent == 50


def test_store_isolates_separate_accounts(conn):
    from execution.ratelimit import AccountBudget, RateLimitStore

    store = RateLimitStore(conn)
    a = AccountBudget(account="0xaaa")
    a.spend(10)
    store.save(a)
    b = AccountBudget(account="0xbbb")
    b.spend(20)
    store.save(b)

    assert store.load("0xaaa").requests_spent == 10
    assert store.load("0xbbb").requests_spent == 20


# ---------------------------------------------------------------------------
# RateLimitManager — the facade order_machine/ws_listener/deadman will use
# ---------------------------------------------------------------------------

def test_manager_spend_persists_across_instances(conn):
    from execution.ratelimit import RateLimitManager

    RateLimitManager(conn).spend("0xabc", 42)
    assert RateLimitManager(conn).status("0xabc").requests_spent == 42


def test_manager_reserve_spend_persists(conn):
    from execution.ratelimit import RateLimitManager

    RateLimitManager(conn).reserve_spend("0xabc", 7, kind="cancel")
    assert RateLimitManager(conn).status("0xabc").reserve_spent == 7


def test_manager_record_volume_persists(conn):
    from execution.ratelimit import RateLimitManager

    RateLimitManager(conn).record_volume("0xabc", 1_000.0)
    assert RateLimitManager(conn).status("0xabc").base_budget == 11_000


def test_manager_alert_flag_persists_no_double_alert_across_reload(conn, monkeypatch):
    import execution.ratelimit as ratelimit

    calls = []
    monkeypatch.setattr(ratelimit, "alert", lambda sev, title, body: calls.append((sev, title, body)))

    ratelimit.RateLimitManager(conn).spend("0xabc", 5_000)
    assert len(calls) == 1

    # A fresh manager instance (e.g. after a process restart) must read the
    # persisted 'alerted' flag and not re-page for the same crossing.
    ratelimit.RateLimitManager(conn).spend("0xabc", 100)
    assert len(calls) == 1


def test_manager_spend_raises_and_does_not_persist_partial_overspend(conn):
    from execution.ratelimit import RateLimitManager, TradingBudgetExhausted

    mgr = RateLimitManager(conn)
    mgr.spend("0xabc", 10_000)
    with pytest.raises(TradingBudgetExhausted):
        mgr.spend("0xabc", 1)
    assert mgr.status("0xabc").requests_spent == 10_000


def test_manager_info_bucket_spend_persists_separately(conn):
    from execution.ratelimit import RateLimitManager

    mgr = RateLimitManager(conn)
    mgr.spend("0xabc", 30_000, bucket="info")
    status = mgr.status("0xabc")
    assert status.info_requests == 30_000
    assert status.requests_spent == 0


# ---------------------------------------------------------------------------
# Heartbeat bucket (board #30): routine deadman leg-1 scheduleCancel pushes
# charge a small dedicated allocation — NEVER the emergency cancel reserve
# (reserve_spend stays exclusively for breaker/flatten/emergency actions)
# and never the normal trading budget.
# ---------------------------------------------------------------------------

def test_heartbeat_bucket_never_touches_trading_or_reserve():
    from execution.ratelimit import AccountBudget

    b = AccountBudget(account="0xabc")
    b.spend(3, bucket="heartbeat")
    assert b.heartbeat_spent == 3
    assert b.requests_spent == 0
    assert b.reserve_spent == 0


def test_heartbeat_bucket_gated_by_its_own_allocation():
    from execution.ratelimit import (
        AccountBudget, HEARTBEAT_ALLOCATION, HeartbeatBudgetExhausted)

    b = AccountBudget(account="0xabc")
    b.spend(HEARTBEAT_ALLOCATION, bucket="heartbeat")
    with pytest.raises(HeartbeatBudgetExhausted):
        b.spend(1, bucket="heartbeat")
    assert b.heartbeat_spent == HEARTBEAT_ALLOCATION  # no partial overspend
    assert b.requests_spent == 0


def test_heartbeat_spend_persists_across_reload(conn):
    from execution.ratelimit import RateLimitManager

    RateLimitManager(conn).spend("0xabc", 7, bucket="heartbeat")
    status = RateLimitManager(conn).status("0xabc")
    assert status.heartbeat_spent == 7
    assert status.requests_spent == 0
    assert status.reserve_spent == 0


def test_apply_schema_adds_heartbeat_column_to_pre_existing_table(conn):
    """DBs created before the heartbeat bucket (no heartbeat_spent column)
    must be upgraded in place by apply_schema — column-guarded ALTER."""
    from execution.ratelimit import apply_schema

    conn.execute(
        """
        CREATE TABLE rate_limit_budget (
            account            TEXT PRIMARY KEY,
            requests_spent     INTEGER NOT NULL DEFAULT 0,
            reserve_spent      INTEGER NOT NULL DEFAULT 0,
            volume_earned_usd  REAL NOT NULL DEFAULT 0,
            info_requests      INTEGER NOT NULL DEFAULT 0,
            alerted            INTEGER NOT NULL DEFAULT 0,
            updated_at         TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO rate_limit_budget (account, requests_spent) VALUES ('0xold', 5)")
    conn.commit()
    apply_schema(conn)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(rate_limit_budget)")}
    assert "heartbeat_spent" in cols
    row = conn.execute(
        "SELECT requests_spent, heartbeat_spent FROM rate_limit_budget "
        "WHERE account='0xold'").fetchone()
    assert row == (5, 0)  # existing rows survive, default 0


# ---------------------------------------------------------------------------
# Board #31b: RateLimitManager's load->mutate->save must be atomic. Two
# processes (scheduler tick + ws listener) sharing one budget row could
# interleave load/save and silently lose a spend — for a rate-limit ledger
# that means blowing through HL's real budget without knowing.
# ---------------------------------------------------------------------------

def test_manager_spend_is_atomic_no_lost_update(tmp_path, monkeypatch):
    """Deterministic lost-update reproduction: a second connection's spend
    sneaks in between the first manager's load and save. With the atomic
    fix (write transaction held from before the read), the interloper must
    be locked out; the winner's write must not erase anyone's spend."""
    import execution.ratelimit as rl

    db = tmp_path / "rl.db"
    conn1 = sqlite3.connect(db)
    conn2 = sqlite3.connect(db)
    conn2.execute("PRAGMA busy_timeout = 0")  # fail fast instead of waiting
    try:
        mgr1 = rl.RateLimitManager(conn1)
        mgr2 = rl.RateLimitManager(conn2)
        mgr2.spend("0xabc", 5)  # seed: requests_spent = 5

        orig_load = rl.RateLimitStore.load
        outcome = {}

        def load_then_interleave(self, account):
            budget = orig_load(self, account)
            if self is mgr1._store and "ran" not in outcome:
                outcome["ran"] = True
                try:
                    mgr2.spend(account, 7)
                    outcome["interleaved"] = "succeeded"
                except sqlite3.OperationalError:
                    outcome["interleaved"] = "locked_out"
            return budget

        monkeypatch.setattr(rl.RateLimitStore, "load", load_then_interleave)
        mgr1.spend("0xabc", 1)
        monkeypatch.setattr(rl.RateLimitStore, "load", orig_load)

        final = rl.RateLimitManager(conn1).status("0xabc").requests_spent
        # Atomicity invariant: the concurrent writer is locked out while the
        # read-modify-write is in flight, and no successful spend is lost.
        assert outcome["interleaved"] == "locked_out"
        assert final == 6  # 5 seeded + 1 from mgr1; the interloper never landed
    finally:
        conn1.close()
        conn2.close()
