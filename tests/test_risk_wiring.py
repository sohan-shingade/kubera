"""Tests for execution.risk_wiring — event-driven risk wiring (P3-EDR, board #10).

Bug loop: RED first — execution/risk_wiring.py does not exist yet.

KUBERA_V2_DESIGN.md §2 "Latency Assumptions" (GAP-13): live risk checks must
be event-driven (every fill + price), not just the 5-min cron. This module is
a WIRING layer only — all risk math is Phase 1's (risk/breakers.py); nothing
here recomputes a threshold. Covers:

  - fire_breakers(): the §0 durable pattern (circuit_breaker_log row + events
    stream publish in the SAME honker transaction) when a Coordination is
    given; risk/breakers.py's own log_decision + commit fallback otherwise.
  - evaluate_and_fire(): thin evaluate -> compose -> fire wrapper, thresholds
    read fresh from risk_limits every call.
  - RiskEventWiring: binds WSListener's five hooks (execution/ws_listener.py
    signatures, board task #6) — on_fill best-effort updates the orders table
    via execution.order_machine.transition (reused, not reinvented) and
    re-runs L2/L3 checks; on_price_update/on_stale_price track per-market
    price age feeding the priority-8 stale-price breaker; on_order_update
    deliberately never mutates order state (D-4 — orderUpdates has no
    snapshot semantics).
  - run_ops_cron_tick(): scheduler-tick-loop wiring for the already-landed
    execution.reconciler.run_ops_cron (P3-REC/P3-ELA) — not a reimplementation.

All tests use temp DBs (tmp_path). firm/ledger.db is NEVER touched. Honker
tests use a real Coordination over a temp file (test_coordination.py's own
discipline: "real honker, no mocks — the boundary is the DB file itself").
No live network calls anywhere.
"""
from __future__ import annotations

import asyncio
import importlib
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

NOW = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
NOWHERE_HALT = Path("/nonexistent/does-not-exist/HALT")


def _mod():
    return importlib.import_module("execution.risk_wiring")


@pytest.fixture(autouse=True)
def _mute_alerts(monkeypatch):
    """Never route real alerts from tests — a critical alert fail-pings
    Healthchecks.io (pages the operator)."""
    breakers = importlib.import_module("risk.breakers")
    monkeypatch.setattr(breakers, "alert", lambda sev, title, body: None)


@pytest.fixture
def db_path(tmp_path):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=path, seed_rules=False)
    return path


@pytest.fixture
def conn(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    yield con
    con.close()


def calm_snapshot(**overrides):
    m = _mod()
    kwargs = dict(daily_loss_pct=0.0, venue_outage=False, usdc_deviation_pct=0.0,
                  oi_drop_pct_1h=0.0, funding_rate_pct_per_hr=0.0)
    kwargs.update(overrides)
    return m.PortfolioSnapshot(**kwargs)


def _insert_order(conn, *, cloid="c1", strategy_id="s1", market="BTC", side="buy",
                   size=1.0, state="acked", exchange_oid="1001", filled_size=0.0,
                   fees_paid=0.0, avg_fill_px=None):
    now = "2026-07-02T00:00:00+00:00"
    conn.execute(
        "INSERT INTO orders (cloid, strategy_id, market, side, order_type, size, "
        "limit_px, state, exchange_oid, filled_size, avg_fill_px, fees_paid, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (cloid, strategy_id, market, side, "limit", size, 100.0, state,
         exchange_oid, filled_size, avg_fill_px, fees_paid, now, now),
    )
    conn.commit()


# ---------------------------------------------------------------------------
# fire_breakers — durable pattern
# ---------------------------------------------------------------------------

def test_fire_breakers_noop_when_nothing_fired(conn):
    m = _mod()
    breakers = importlib.import_module("risk.breakers")
    decision = breakers.Decision(action=None, priority=None, fired=[])
    assert m.fire_breakers(conn, decision, NOW) == []
    assert conn.execute("SELECT count(*) FROM circuit_breaker_log").fetchone()[0] == 0


def test_fire_breakers_plain_conn_writes_row_and_commits(db_path, conn):
    m = _mod()
    breakers = importlib.import_module("risk.breakers")
    fired = [breakers.FiredBreaker(2, "daily_loss", "halt_all", 5.0, executed=True)]
    decision = breakers.Decision(action="halt_all", priority=2, fired=fired)
    event_ids = m.fire_breakers(conn, decision, NOW)
    assert len(event_ids) == 1

    # A second, independent connection must see the row — proves the write
    # was actually committed, not left pending on `conn`.
    con2 = sqlite3.connect(db_path)
    row = con2.execute(
        "SELECT trigger_type, action_taken FROM circuit_breaker_log WHERE event_id = ?",
        (event_ids[0],),
    ).fetchone()
    con2.close()
    assert row == ("daily_loss", "halt_all")


def test_fire_breakers_durable_honker_path_writes_row_and_publishes_event(db_path, conn):
    m = _mod()
    breakers = importlib.import_module("risk.breakers")
    coord_mod = importlib.import_module("orchestrator.coordination")
    coord = coord_mod.Coordination(db_path)
    try:
        fired = [breakers.FiredBreaker(8, "stale_price", "halt_pair", 65.0,
                                        scope="BTC", executed=True)]
        decision = breakers.Decision(action="halt_pair", priority=8, fired=fired)
        event_ids = m.fire_breakers(conn, decision, NOW, coord=coord)
        assert len(event_ids) == 1

        row = conn.execute(
            "SELECT trigger_type FROM circuit_breaker_log WHERE event_id = ?",
            (event_ids[0],),
        ).fetchone()
        assert row[0] == "stale_price"

        async def drain():
            it = coord.events.subscribe(from_offset=0)
            ev = await asyncio.wait_for(it.__anext__(), timeout=5.0)
            return ev.payload

        payload = asyncio.run(drain())
        assert payload["type"] == "circuit_breaker_fired"
        assert payload["event_ids"] == event_ids
        assert payload["priority"] == 8
    finally:
        coord.close()


# ---------------------------------------------------------------------------
# evaluate_and_fire
# ---------------------------------------------------------------------------

def test_evaluate_and_fire_calm_inputs_no_row(conn, tmp_path):
    m = _mod()
    breakers = importlib.import_module("risk.breakers")
    inputs = breakers.BreakerInputs(
        halt_file=tmp_path / "HALT", daily_loss_pct=0.0, venue_outage=False,
        usdc_deviation_pct=0.0, oi_drop_pct_1h=0.0, funding_rate_pct_per_hr=0.0,
        strategy_drawdown_pct={}, price_age_seconds={},
    )
    decision = m.evaluate_and_fire(conn, inputs, NOW)
    assert decision.action is None
    assert conn.execute("SELECT count(*) FROM circuit_breaker_log").fetchone()[0] == 0


def test_evaluate_and_fire_breach_writes_and_returns_decision(conn, tmp_path):
    m = _mod()
    breakers = importlib.import_module("risk.breakers")
    inputs = breakers.BreakerInputs(
        halt_file=tmp_path / "HALT", daily_loss_pct=10.0, venue_outage=False,
        usdc_deviation_pct=0.0, oi_drop_pct_1h=0.0, funding_rate_pct_per_hr=0.0,
        strategy_drawdown_pct={}, price_age_seconds={},
    )
    decision = m.evaluate_and_fire(conn, inputs, NOW)
    assert decision.priority == 2
    assert decision.action == "halt_all"
    row = conn.execute("SELECT trigger_type FROM circuit_breaker_log").fetchone()
    assert row[0] == "daily_loss"


def test_evaluate_and_fire_reads_thresholds_fresh_every_call(conn, tmp_path):
    """An operator's live risk_limits edit must take effect on the very next
    event — thresholds are never cached across calls."""
    m = _mod()
    breakers = importlib.import_module("risk.breakers")
    inputs = breakers.BreakerInputs(
        halt_file=tmp_path / "HALT", daily_loss_pct=2.5, venue_outage=False,
        usdc_deviation_pct=0.0, oi_drop_pct_1h=0.0, funding_rate_pct_per_hr=0.0,
        strategy_drawdown_pct={}, price_age_seconds={},
    )
    # Seeded daily_loss_halt threshold is 3.0% — 2.5% does not breach.
    assert m.evaluate_and_fire(conn, inputs, NOW).action is None

    # Operator tightens the threshold below 2.5% — must take effect on the
    # very next call, no cached thresholds.
    conn.execute("UPDATE risk_limits SET threshold = 2.0 WHERE limit_id = 'daily_loss_halt'")
    conn.commit()
    decision = m.evaluate_and_fire(conn, inputs, NOW + timedelta(seconds=1))
    assert decision.action == "halt_all"


# ---------------------------------------------------------------------------
# RiskEventWiring — on_price_update / on_stale_price
# ---------------------------------------------------------------------------

def test_on_price_update_tracks_age_and_fires_stale_breaker_after_threshold(conn):
    m = _mod()
    clock = {"now": NOW}
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: clock["now"],
    )
    wiring.on_price_update({"mids": {"BTC": "50000.0"}})
    assert conn.execute("SELECT count(*) FROM circuit_breaker_log").fetchone()[0] == 0

    # Seeded stale_price_halt threshold is 60s (strictly >). Advance past it
    # without another BTC price update, then observe a DIFFERENT market.
    clock["now"] = NOW + timedelta(seconds=61)
    wiring.on_price_update({"mids": {"ETH": "3000.0"}})

    rows = conn.execute(
        "SELECT trigger_type, action_taken FROM circuit_breaker_log"
    ).fetchall()
    assert any(r[0] == "stale_price" for r in rows)


def test_on_stale_price_forces_max_age_even_if_never_seen(conn):
    m = _mod()
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    wiring.on_stale_price(["SOL"])
    rows = conn.execute(
        "SELECT trigger_type FROM circuit_breaker_log WHERE trigger_type='stale_price'"
    ).fetchall()
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# RiskEventWiring — on_fill
# ---------------------------------------------------------------------------

def test_on_fill_updates_orders_table_via_order_machine(conn):
    m = _mod()
    _insert_order(conn, cloid="c1", exchange_oid="1001", state="acked", size=1.0)
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    wiring.on_fill({"oid": 1001, "sz": "1.0", "px": "50000.0", "fee": "2.5", "tid": 1})

    row = conn.execute(
        "SELECT state, filled_size, avg_fill_px, fees_paid FROM orders WHERE cloid='c1'"
    ).fetchone()
    assert row["state"] == "filled"
    assert row["filled_size"] == pytest.approx(1.0)
    assert row["avg_fill_px"] == pytest.approx(50000.0)
    assert row["fees_paid"] == pytest.approx(2.5)


def test_on_fill_partial_fill_stays_partial_then_completes(conn):
    m = _mod()
    _insert_order(conn, cloid="c1", exchange_oid="1001", state="acked", size=2.0)
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    wiring.on_fill({"oid": 1001, "sz": "1.0", "px": "50000.0", "fee": "1.0"})
    row = conn.execute("SELECT state, filled_size FROM orders WHERE cloid='c1'").fetchone()
    assert row["state"] == "partial"
    assert row["filled_size"] == pytest.approx(1.0)

    wiring.on_fill({"oid": 1001, "sz": "1.0", "px": "51000.0", "fee": "1.0"})
    row = conn.execute(
        "SELECT state, filled_size, avg_fill_px, fees_paid FROM orders WHERE cloid='c1'"
    ).fetchone()
    assert row["state"] == "filled"
    assert row["filled_size"] == pytest.approx(2.0)
    assert row["avg_fill_px"] == pytest.approx((50000.0 + 51000.0) / 2)
    assert row["fees_paid"] == pytest.approx(2.0)


def test_on_fill_unmatched_oid_does_not_crash_and_still_runs_risk_checks(conn):
    m = _mod()
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(daily_loss_pct=10.0),
        clock=lambda: NOW,
    )
    wiring.on_fill({"oid": 9999, "sz": "1.0", "px": "1.0", "fee": "0.0"})
    assert conn.execute("SELECT count(*) FROM orders").fetchone()[0] == 0
    rows = conn.execute(
        "SELECT trigger_type FROM circuit_breaker_log WHERE trigger_type='daily_loss'"
    ).fetchall()
    assert len(rows) == 1


def test_on_fill_terminal_order_never_re_applied(conn):
    m = _mod()
    _insert_order(conn, cloid="c1", exchange_oid="1001", state="filled",
                   size=1.0, filled_size=1.0, avg_fill_px=100.0, fees_paid=1.0)
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    wiring.on_fill({"oid": 1001, "sz": "1.0", "px": "999.0", "fee": "999.0"})
    row = conn.execute(
        "SELECT filled_size, avg_fill_px, fees_paid FROM orders WHERE cloid='c1'"
    ).fetchone()
    assert row["filled_size"] == pytest.approx(1.0)
    assert row["avg_fill_px"] == pytest.approx(100.0)
    assert row["fees_paid"] == pytest.approx(1.0)


def test_on_fill_replay_of_applied_tid_is_idempotent_across_restart(conn):
    """Board #28: a WS snapshot replay of an already-applied tid must be a
    true no-op — filled_size must NOT double-count. Simulates a restart
    mid-partial-fill: the startup resolver's REST query wrote filled_size=6
    absolutely (execution/resolver.py:116-119), and the fill that produced
    that 6 was already recorded in applied_fills (as on_fill itself would
    have done pre-crash). A WS reconnect snapshot then re-delivers the SAME
    tid — execution/ws_listener.py's in-memory _seen_fill_tids dedup does
    not survive the restart, so on_fill sees it again."""
    m = _mod()
    _insert_order(conn, cloid="c1", exchange_oid="1001", state="partial",
                   size=10.0, filled_size=6.0, avg_fill_px=100.0, fees_paid=3.0)
    conn.execute(
        "INSERT INTO applied_fills (cloid, tid, size, px, fee, ts) "
        "VALUES ('c1', 'T1', 6.0, 100.0, 3.0, '2026-07-01T00:00:00+00:00')"
    )
    conn.commit()

    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    # Replay: same tid, same fill data — the WS snapshot re-delivery.
    wiring.on_fill({"oid": 1001, "sz": "6.0", "px": "100.0", "fee": "3.0", "tid": "T1"})

    row = conn.execute(
        "SELECT state, filled_size, fees_paid FROM orders WHERE cloid='c1'"
    ).fetchone()
    assert row["state"] == "partial"
    assert row["filled_size"] == pytest.approx(6.0)
    assert row["fees_paid"] == pytest.approx(3.0)
    assert conn.execute(
        "SELECT COUNT(*) FROM applied_fills WHERE cloid='c1'"
    ).fetchone()[0] == 1  # replay did not add a second row

    # A genuinely NEW tid completes the order legitimately.
    wiring.on_fill({"oid": 1001, "sz": "4.0", "px": "101.0", "fee": "1.0", "tid": "T2"})
    row = conn.execute(
        "SELECT state, filled_size, fees_paid FROM orders WHERE cloid='c1'"
    ).fetchone()
    assert row["state"] == "filled"
    assert row["filled_size"] == pytest.approx(10.0)
    assert row["fees_paid"] == pytest.approx(4.0)


def test_on_fill_reads_drawdown_tracker_into_breaker_check(conn):
    """Strategy drawdown above the seeded threshold (20%) fires priority-7
    retire — proves drawdown_tracker (maintained elsewhere by
    risk/monitors.py) feeds the event-driven check; nothing here recomputes
    equity or drawdown."""
    m = _mod()
    conn.execute(
        "INSERT INTO drawdown_tracker (strategy_id, hwm, current_dd, max_dd, "
        "dd_start, updated_at) VALUES ('s1', 100.0, 25.0, 25.0, ?, ?)",
        ("2026-07-01T00:00:00+00:00", "2026-07-01T00:00:00+00:00"),
    )
    conn.commit()
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    wiring.on_fill({"oid": 42})
    rows = conn.execute(
        "SELECT trigger_type FROM circuit_breaker_log WHERE trigger_type='strategy_max_dd'"
    ).fetchall()
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# RiskEventWiring — on_order_update (D-4: no snapshot semantics, never trusted)
# ---------------------------------------------------------------------------

def test_on_order_update_never_mutates_orders_table(conn):
    m = _mod()
    _insert_order(conn, cloid="c1", exchange_oid="1001", state="acked", size=1.0)
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    wiring.on_order_update({"oid": 1001, "status": "filled"})
    row = conn.execute("SELECT state FROM orders WHERE cloid='c1'").fetchone()
    assert row["state"] == "acked"


def test_on_reconnect_reconcile_orders_hook_is_callable_and_non_crashing(conn):
    m = _mod()
    wiring = m.RiskEventWiring(
        conn, halt_file=NOWHERE_HALT,
        portfolio_snapshot_fn=lambda: calm_snapshot(),
        clock=lambda: NOW,
    )
    wiring.on_reconnect_reconcile_orders()  # must not raise


# ---------------------------------------------------------------------------
# run_ops_cron_tick — periodic-path scheduler wiring (thin re-export)
# ---------------------------------------------------------------------------

def test_run_ops_cron_tick_noop_when_no_sub_accounts(conn):
    m = _mod()
    result = m.run_ops_cron_tick(conn, now=NOW)
    assert result["reconciliation"] == {}
    assert set(result["liveness"]) == {"fill_silence", "position_drift", "fee_drift"}


def test_unconfigured_hl_client_factory_raises_clearly():
    m = _mod()
    with pytest.raises(RuntimeError, match="no live/testnet"):
        m._unconfigured_hl_client_factory("sub1")


def test_market_data_price_lookup_reads_latest_candle(tmp_path, monkeypatch):
    m = _mod()
    store = importlib.import_module("datax.store")
    md_path = tmp_path / "market_data.db"
    monkeypatch.setattr(store, "MARKET_DATA_PATH", md_path)
    sc = store.connect(md_path)
    store.init_schema(sc)
    store.upsert_candles(sc, [
        {"coin": "BTC", "interval": "1h", "t_open": 1000, "open": 1, "high": 1,
         "low": 1, "close": 100.0, "volume": 1, "trade_count": 1},
        {"coin": "BTC", "interval": "1h", "t_open": 2000, "open": 1, "high": 1,
         "low": 1, "close": 200.0, "volume": 1, "trade_count": 1},
    ])
    sc.close()

    assert m._market_data_price_lookup("BTC") == pytest.approx(200.0)


def test_market_data_price_lookup_raises_when_no_candles(tmp_path, monkeypatch):
    m = _mod()
    store = importlib.import_module("datax.store")
    md_path = tmp_path / "market_data.db"
    monkeypatch.setattr(store, "MARKET_DATA_PATH", md_path)
    sc = store.connect(md_path)
    store.init_schema(sc)
    sc.close()
    with pytest.raises(RuntimeError):
        m._market_data_price_lookup("DOGE")


# ---------------------------------------------------------------------------
# scheduler.tick() wiring — non-fatal, real no-op today (no sub-accounts yet)
# ---------------------------------------------------------------------------

@pytest.fixture
def temp_firm(tmp_path, monkeypatch):
    """Mirrors tests/test_scheduler_coordination.py's temp_firm fixture:
    redirect the ledger AND the firm root to a temp tree with a real kubera
    schema. NEVER touches firm/ledger.db. orchestrator.FIRM_ROOT is the
    canonical, call-time-resolved knob (P3, closing the wart #27 duality);
    scheduler.FIRM_ROOT is a deprecated alias no longer read internally,
    patched here too for belt-and-suspenders."""
    ledger_mod = importlib.import_module("orchestrator.ledger")
    sched = importlib.import_module("orchestrator.scheduler")
    orchestrator_mod = importlib.import_module("orchestrator")
    firm = tmp_path / "firm"
    firm.mkdir()
    db = firm / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db)
    monkeypatch.setattr(orchestrator_mod, "FIRM_ROOT", firm)
    monkeypatch.setattr(sched, "FIRM_ROOT", firm)
    ledger_mod.init_ledger(path=db, seed_rules=True)
    return db


def test_tick_invokes_ops_cron_and_is_a_real_noop_with_no_sub_accounts(temp_firm, monkeypatch):
    sched = importlib.import_module("orchestrator.scheduler")
    m = _mod()
    calls = []
    original = m.run_ops_cron_tick

    def _spy(conn, **kwargs):
        calls.append(True)
        return original(conn, **kwargs)

    monkeypatch.setattr(m, "run_ops_cron_tick", _spy)
    summary = sched.tick(mock=True)
    assert calls, "scheduler.tick() must call run_ops_cron_tick every tick"
    assert not any(a["type"] == "risk_ops_cron" for a in summary["actions"]), \
        "no capital_allocation sub_accounts exist yet — must be a real no-op"


def test_tick_survives_ops_cron_hl_client_factory_raising(temp_firm, monkeypatch):
    """If a capital_allocation row somehow gets a sub_account before real
    credential wiring lands, _unconfigured_hl_client_factory raises loudly —
    the tick loop must not crash (non-fatal wrap), just log and move on."""
    ledger_mod = importlib.import_module("orchestrator.ledger")
    sched = importlib.import_module("orchestrator.scheduler")
    with ledger_mod.ledger(temp_firm) as conn:
        conn.execute(
            "INSERT INTO agents (agent_id, role, created_at) VALUES ('r1', 'researcher', ?)",
            (NOW.isoformat(),),
        )
        conn.execute(
            "INSERT INTO signals (signal_id, researcher_id, created_at, asset_class, "
            "artifact_path, status) VALUES ('sig1', 'r1', ?, 'crypto', '/tmp/x.py', 'approved')",
            (NOW.isoformat(),),
        )
        conn.execute(
            "INSERT INTO strategies (strategy_id, parent_signal_id, created_at, "
            "artifact_path, stage) VALUES ('s1', 'sig1', ?, '/tmp/x.py', 'live_simulated')",
            (NOW.isoformat(),),
        )
        conn.execute(
            "INSERT INTO capital_allocation (strategy_id, stage, status, target_pct, "
            "current_pct, sub_account) VALUES ('s1', 'live', 'live', 10.0, 10.0, 'sub1')"
        )
    summary = sched.tick(mock=True)  # must not raise
    assert isinstance(summary, dict)
