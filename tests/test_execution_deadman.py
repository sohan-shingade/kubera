"""Tests for execution.deadman — 3-Leg Deadman, legs 1 + 3 (P3-DM, board #8).

Bug loop: RED first — execution/deadman.py does not exist yet at the time
these are written. They will fail with ImportError until it lands.

Covers KUBERA_V2_DESIGN.md §2b "3-Leg Deadman" (resolves flow #13):
  - Leg 1: HL native `scheduleCancel` pushed to now+10min on every call
    (push_schedule_cancel); spends exclusively from the rate-limit reserve
    (execution.ratelimit.reserve_spend) — never the normal trading budget.
  - Leg 3: position policy — positions <= the seeded
    `position_ride_notional_usd` threshold ($500 design default,
    orchestrator/seeds.py) may ride; above it, the degraded-mode loop
    (breaker priority 3) flattens via reduce-only IOC orders through
    execution.order_machine.OrderMachine, also spending from the reserve.
    Pages the operator every 15 minutes while degraded mode stays active
    (design flow #16 composition note), and exits degraded mode
    (risk.breakers.DegradedModeState) once every position is at/under the
    ride threshold.

Leg 2 (external Healthchecks.io ping) is already shipped — Phase 0,
tests/test_deadman.py — out of scope here.

All DB tests use temp ledgers (tmp_path); firm/ledger.db is never touched.
No live network calls — the exchange client is an in-memory fake
implementing only schedule_cancel()/order() (execution.ExchangeClient-shaped
plus schedule_cancel, per hl_client.HLClient's real surface).
"""
from __future__ import annotations

import importlib
from datetime import datetime, timedelta, timezone

import pytest

deadman = importlib.import_module("execution.deadman")
order_machine_mod = importlib.import_module("execution.order_machine")
ratelimit_mod = importlib.import_module("execution.ratelimit")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _mute_alerts(monkeypatch):
    """Never route real alerts from tests — a critical alert fail-pings
    Healthchecks.io (pages the operator). Alert-assertion tests re-monkeypatch
    the captured module's `alert` with their own recorder."""
    monkeypatch.setattr(deadman, "alert", lambda sev, title, body: None)
    import risk.breakers as breakers_mod
    monkeypatch.setattr(breakers_mod, "alert", lambda sev, title, body: None)


@pytest.fixture
def conn(tmp_path):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = ledger_mod._connect(db_path)
    yield con
    con.close()


@pytest.fixture
def rate_limit(conn):
    return ratelimit_mod.RateLimitManager(conn)


class FakeExchangeClient:
    """In-memory fake — schedule_cancel() (leg 1) + the ExchangeClient
    Protocol surface order_machine.OrderMachine needs (leg 3's flatten
    orders route through OrderMachine, not a raw client call)."""

    def __init__(self, order_response=None):
        self.schedule_cancel_calls: list[int | None] = []
        self.order_calls: list[dict] = []
        self.order_response = order_response or {
            "status": "ok",
            "response": {"data": {"statuses": [{"resting": {"oid": 1}}]}},
        }

    def schedule_cancel(self, time_ms):
        self.schedule_cancel_calls.append(time_ms)
        return {"status": "ok"}

    def order(self, market, is_buy, size, limit_px, order_type, reduce_only=False, cloid=None):
        self.order_calls.append(dict(
            market=market, is_buy=is_buy, size=size, limit_px=limit_px,
            order_type=order_type, reduce_only=reduce_only, cloid=cloid,
        ))
        return self.order_response

    def cancel_by_cloid(self, market, cloid):
        return {"status": "ok"}

    def query_order_by_cloid(self, cloid, address=None):
        return {"status": "ok"}


def _price_lookup(prices: dict[str, float]):
    return lambda market: prices[market]


# ---------------------------------------------------------------------------
# Leg 1 — scheduleCancel push
# ---------------------------------------------------------------------------

class TestPushScheduleCancel:
    def test_pushes_to_now_plus_horizon(self, rate_limit):
        client = FakeExchangeClient()
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        target_ms = deadman.push_schedule_cancel(
            client, rate_limit, account="acct1", now=now)

        expected_ms = int(now.timestamp() * 1000) + deadman.SCHEDULE_CANCEL_HORIZON_MS
        assert target_ms == expected_ms
        assert client.schedule_cancel_calls == [expected_ms]

    def test_each_tick_advances_target_forward(self, rate_limit):
        """Process staying alive keeps pushing T forward — two ticks a
        minute apart produce two increasing targets."""
        client = FakeExchangeClient()
        now1 = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
        now2 = now1 + timedelta(minutes=1)

        t1 = deadman.push_schedule_cancel(client, rate_limit, account="acct1", now=now1)
        t2 = deadman.push_schedule_cancel(client, rate_limit, account="acct1", now=now2)

        assert t2 > t1
        assert client.schedule_cancel_calls == [t1, t2]

    def test_spends_from_heartbeat_never_trading_or_reserve(self, rate_limit):
        """A crash-death scenario means the deadman itself must never be
        starved by normal order flow burning the trading budget — and
        (board #30) routine pushes must not drain the emergency cancel
        reserve either: leg 1 charges the dedicated heartbeat allocation."""
        client = FakeExchangeClient()
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        deadman.push_schedule_cancel(client, rate_limit, account="acct1", now=now)

        status = rate_limit.status("acct1")
        assert status.heartbeat_spent == 1
        assert status.reserve_spent == 0
        assert status.requests_spent == 0

    def test_both_budgets_exhausted_propagates(self, rate_limit):
        """If the heartbeat allocation AND its reserve fallback are both
        exhausted, push_schedule_cancel must raise rather than silently
        skip — a silent skip would mean the exchange-side deadman quietly
        stops advancing."""
        rate_limit.spend("acct1", n=ratelimit_mod.HEARTBEAT_ALLOCATION,
                         bucket="heartbeat")
        status = rate_limit.status("acct1")
        rate_limit.reserve_spend("acct1", n=status.reserve_capacity, kind="cancel")

        client = FakeExchangeClient()
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
        with pytest.raises(ratelimit_mod.ReserveExhausted):
            deadman.push_schedule_cancel(client, rate_limit, account="acct1", now=now)


# ---------------------------------------------------------------------------
# Leg 3 — position ride/flatten policy
# ---------------------------------------------------------------------------

class TestPositionsToFlatten:
    def test_reads_ride_threshold_from_seeded_risk_limits(self, conn):
        """$500 default ride threshold — orchestrator/seeds.py
        position_ride_notional_usd — not a hardcoded constant."""
        row = conn.execute(
            "SELECT threshold FROM risk_limits WHERE limit_id = "
            "'position_ride_notional_usd'").fetchone()
        assert row is not None
        assert row["threshold"] == 500.0

    def test_excludes_positions_at_or_under_threshold(self, conn):
        positions = {"BTC-PERP": 0.01}  # 0.01 * 40000 = $400 <= $500
        result = deadman.positions_to_flatten(
            conn, positions, _price_lookup({"BTC-PERP": 40_000.0}))
        assert result == {}

    def test_includes_positions_over_threshold(self, conn):
        positions = {"BTC-PERP": 0.02}  # 0.02 * 40000 = $800 > $500
        result = deadman.positions_to_flatten(
            conn, positions, _price_lookup({"BTC-PERP": 40_000.0}))
        assert result == {"BTC-PERP": 0.02}

    def test_short_position_notional_uses_absolute_value(self, conn):
        positions = {"BTC-PERP": -0.02}  # short 0.02 -> |$800| > $500
        result = deadman.positions_to_flatten(
            conn, positions, _price_lookup({"BTC-PERP": 40_000.0}))
        assert result == {"BTC-PERP": -0.02}

    def test_zero_position_never_flattened(self, conn):
        positions = {"BTC-PERP": 0.0}
        result = deadman.positions_to_flatten(
            conn, positions, _price_lookup({"BTC-PERP": 40_000.0}))
        assert result == {}

    def test_raises_when_ride_threshold_row_missing(self, conn):
        conn.execute(
            "DELETE FROM risk_limits WHERE limit_id = 'position_ride_notional_usd'")
        conn.commit()
        with pytest.raises(RuntimeError):
            deadman.positions_to_flatten(
                conn, {"BTC-PERP": 1.0}, _price_lookup({"BTC-PERP": 40_000.0}))


# ---------------------------------------------------------------------------
# Leg 3 — DeadmanFlattener degraded-mode loop
# ---------------------------------------------------------------------------

class TestDeadmanFlattener:
    def _flattener(self, conn, client, rate_limit, strategy_id="strat1", account="acct1"):
        om = order_machine_mod.OrderMachine(conn, client)
        return deadman.DeadmanFlattener(
            conn=conn, order_machine=om, rate_limit=rate_limit,
            account=account, strategy_id=strategy_id,
        )

    def test_over_threshold_long_position_places_reduce_only_sell(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        placed = flattener.tick(
            now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))

        assert len(placed) == 1
        assert client.order_calls[0]["market"] == "BTC-PERP"
        assert client.order_calls[0]["is_buy"] is False  # long -> sell to flatten
        assert client.order_calls[0]["reduce_only"] is True
        assert client.order_calls[0]["size"] == 0.02
        assert client.order_calls[0]["order_type"] == {"limit": {"tif": "Ioc"}}

    def test_over_threshold_short_position_places_reduce_only_buy(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        placed = flattener.tick(
            now, {"BTC-PERP": -0.02}, _price_lookup({"BTC-PERP": 40_000.0}))

        assert len(placed) == 1
        assert client.order_calls[0]["is_buy"] is True  # short -> buy to flatten

    def test_under_threshold_position_left_riding_no_order(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        placed = flattener.tick(
            now, {"BTC-PERP": 0.01}, _price_lookup({"BTC-PERP": 40_000.0}))

        assert placed == []
        assert client.order_calls == []

    def test_flatten_order_spends_from_reserve_not_trading_budget(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        flattener.tick(now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))

        status = rate_limit.status("acct1")
        assert status.reserve_spent == 1
        assert status.requests_spent == 0

    def test_enters_degraded_mode_when_flattening(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        flattener.tick(now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))

        assert flattener.state.active is True

    def test_exits_degraded_mode_once_flat(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        flattener.tick(now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))
        assert flattener.state.active is True

        # Next tick: the position is gone (flatten filled) -> exit degraded mode.
        placed = flattener.tick(
            now + timedelta(seconds=5), {}, _price_lookup({"BTC-PERP": 40_000.0}))

        assert placed == []
        assert flattener.state.active is False

    def test_exits_degraded_mode_when_only_ride_eligible_remains(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        flattener.tick(now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))
        placed = flattener.tick(
            now + timedelta(seconds=5), {"BTC-PERP": 0.01},
            _price_lookup({"BTC-PERP": 40_000.0}))

        assert placed == []
        assert flattener.state.active is False

    def test_pages_operator_at_most_once_within_15_minutes(self, conn, rate_limit, monkeypatch):
        pages = []
        monkeypatch.setattr(deadman, "alert",
                             lambda sev, title, body: pages.append((sev, title, body)))
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        flattener.tick(now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))
        flattener.tick(now + timedelta(minutes=5), {"BTC-PERP": 0.02},
                        _price_lookup({"BTC-PERP": 40_000.0}))

        assert len(pages) == 1

    def test_pages_operator_again_after_15_minutes(self, conn, rate_limit, monkeypatch):
        pages = []
        monkeypatch.setattr(deadman, "alert",
                             lambda sev, title, body: pages.append((sev, title, body)))
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        flattener.tick(now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))
        flattener.tick(now + timedelta(minutes=16), {"BTC-PERP": 0.02},
                        _price_lookup({"BTC-PERP": 40_000.0}))

        assert len(pages) == 2

    def test_multiple_over_threshold_markets_each_get_a_distinct_order(self, conn, rate_limit):
        client = FakeExchangeClient()
        flattener = self._flattener(conn, client, rate_limit)
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        placed = flattener.tick(
            now, {"BTC-PERP": 0.02, "ETH-PERP": 1.0},
            _price_lookup({"BTC-PERP": 40_000.0, "ETH-PERP": 2_000.0}))

        assert len(placed) == 2
        cloids = {row["cloid"] for row in placed}
        assert len(cloids) == 2  # distinct idempotent cloids, no collision


# ---------------------------------------------------------------------------
# Board #29: the deadman flatten path must survive a strategy pause — it is
# the emergency exemption to order_machine's StrategyPaused chokepoint, and
# a paused strategy (reconciler drift-halt) is exactly when it runs.
# ---------------------------------------------------------------------------

class TestFlattenerPauseExemption:
    def _paused_strategy(self, conn, strategy_id="strat1"):
        conn.execute(
            "INSERT INTO agents (agent_id, role, created_at) VALUES "
            "('agent1', 'researcher', '2026-01-01T00:00:00Z')")
        conn.execute(
            "INSERT INTO signals (signal_id, researcher_id, created_at, "
            "asset_class, artifact_path, status) VALUES ('sig1', 'agent1', "
            "'2026-01-01T00:00:00Z', 'crypto', '/tmp/x.py', 'approved')")
        conn.execute(
            "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
            "artifact_path, created_at) VALUES (?, 'sig1', 'paused', "
            "'/tmp/s.py', '2026-01-01T00:00:00Z')",
            (strategy_id,),
        )
        conn.commit()

    def test_flatten_still_places_when_strategy_paused(self, conn, rate_limit):
        self._paused_strategy(conn)
        client = FakeExchangeClient()
        om = order_machine_mod.OrderMachine(conn, client)
        flattener = deadman.DeadmanFlattener(
            conn=conn, order_machine=om, rate_limit=rate_limit,
            account="acct1", strategy_id="strat1",
        )
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        placed = flattener.tick(
            now, {"BTC-PERP": 0.02}, _price_lookup({"BTC-PERP": 40_000.0}))

        assert len(placed) == 1
        assert client.order_calls[0]["reduce_only"] is True
        assert client.order_calls[0]["is_buy"] is False


# ---------------------------------------------------------------------------
# Board #30: routine leg-1 heartbeats must not drain the emergency cancel
# reserve. push-near-expiry cadence (re-push only when less than half the
# horizon remains) + a dedicated heartbeat allocation in ratelimit;
# reserve_spend stays exclusively for breaker/flatten/emergency actions.
# ---------------------------------------------------------------------------

class TestScheduleCancelHeartbeat:
    def test_seven_days_of_minute_ticks_leave_reserve_untouched(self, rate_limit):
        """The review scenario: ~10k reserve for a zero-volume account died
        in ~a week of every-tick reserve-charged pushes, after which
        ReserveExhausted killed leg 1 AND the leg-3 flatten. 7 days of 1-min
        ticks must leave reserve capacity fully intact, pushing ~every
        5 minutes (half the 10-min horizon), not every tick."""
        client = FakeExchangeClient()
        hb = deadman.ScheduleCancelHeartbeat(
            client=client, rate_limit=rate_limit, account="acct1")
        start = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        minutes = 7 * 24 * 60
        pushes = 0
        for minute in range(minutes):
            if hb.tick(start + timedelta(minutes=minute)) is not None:
                pushes += 1

        status = rate_limit.status("acct1")
        assert status.reserve_spent == 0            # reserve untouched
        assert status.requests_spent == 0           # trading budget untouched
        assert status.reserve_capacity == 10_000    # zero-volume account intact
        # 10-min horizon, re-push when <= half remains -> every 5 minutes.
        assert pushes == minutes // 5
        assert status.heartbeat_spent == pushes

    def test_tick_pushes_immediately_when_never_pushed(self, rate_limit):
        client = FakeExchangeClient()
        hb = deadman.ScheduleCancelHeartbeat(
            client=client, rate_limit=rate_limit, account="acct1")
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
        target = hb.tick(now)
        expected = int(now.timestamp() * 1000) + deadman.SCHEDULE_CANCEL_HORIZON_MS
        assert target == expected
        assert client.schedule_cancel_calls == [expected]

    def test_tick_skips_while_horizon_ample_then_repushes(self, rate_limit):
        client = FakeExchangeClient()
        hb = deadman.ScheduleCancelHeartbeat(
            client=client, rate_limit=rate_limit, account="acct1")
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
        hb.tick(now)
        # 4 minutes later: >5 min of the 10-min horizon remains -> no push.
        assert hb.tick(now + timedelta(minutes=4)) is None
        # 5 minutes later: half the window remains -> re-push.
        assert hb.tick(now + timedelta(minutes=5)) is not None
        assert len(client.schedule_cancel_calls) == 2

    def test_heartbeat_exhaustion_falls_back_to_reserve(self, rate_limit):
        """Emergency path: if the heartbeat allocation is somehow exhausted,
        the push draws from the reserve rather than letting the venue-side
        deadman quietly stop advancing."""
        rate_limit.spend("acct1", n=ratelimit_mod.HEARTBEAT_ALLOCATION,
                         bucket="heartbeat")
        client = FakeExchangeClient()
        now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)

        deadman.push_schedule_cancel(client, rate_limit, account="acct1", now=now)

        status = rate_limit.status("acct1")
        assert status.reserve_spent == 1
        assert len(client.schedule_cancel_calls) == 1
