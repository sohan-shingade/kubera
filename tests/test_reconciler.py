"""P3-REC: execution/reconciler.py — Position Reconciler (RED-first per
CLAUDE.md bug loop).

KUBERA_V2_DESIGN.md §2b "Position Reconciliation" (audit flow #22, "the
biggest single omission"): the DB's belief and the exchange's reality WILL
diverge (crash mid-order, missed fill event, manual intervention).

  - fetch exchange positions (injected fake HLClient) vs the ledger's belief
    (net signed size from `orders` fill history) per (strategy, market).
  - ANY nonzero mismatch halts new orders for the strategy
    (strategies.stage = 'paused') and writes a reconciliation_log row.
  - Mismatches whose |delta_usd| exceeds the seeded econ_liveness_drift_usd
    threshold ($50, per §2b) additionally page the operator (critical
    alert) — the required induced-mismatch pre-launch test.
  - Clean case (ledger == exchange): action='none', no halt, no alert.
  - get_reconciled_positions() always asks the exchange directly — the Risk
    Engine's "reconciled state, never raw ledger belief" read path.

All DB tests use temp ledgers (tmp_path); firm/ledger.db is never touched.
No live network calls — hl_client is a fake implementing user_state().
"""
from __future__ import annotations

import importlib
import sqlite3
from datetime import datetime, timezone

import pytest

reconciler = importlib.import_module("execution.reconciler")
liveness = importlib.import_module("risk.liveness")

NOW = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def _mute_alerts(monkeypatch):
    """Never route real alerts from tests — a critical alert fail-pings
    Healthchecks.io (pages the operator). Alert-assertion tests re-monkeypatch
    reconciler.alert with their own capture."""
    monkeypatch.setattr(reconciler, "alert", lambda sev, title, body: None)


@pytest.fixture
def conn(tmp_path):
    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    con = ledger_mod._connect(db_path)
    yield con
    con.close()


class FakeHLClient:
    """Fake exchange client — user_state() returns the injected canned
    response, keyed by address, mirroring HLClient's signature."""

    def __init__(self, states: dict[str, dict]):
        self._states = states

    def user_state(self, address: str | None = None) -> dict:
        return self._states.get(address, {"assetPositions": []})


def _asset_positions(*coin_size_pairs) -> dict:
    return {
        "assetPositions": [
            {"position": {"coin": coin, "szi": str(size)}}
            for coin, size in coin_size_pairs
        ]
    }


def _make_agent_and_signal(conn, *, agent_id="agent1", signal_id="sig1"):
    conn.execute(
        "INSERT INTO agents (agent_id, role, created_at) VALUES (?, 'researcher', ?)",
        (agent_id, "2026-01-01T00:00:00Z"),
    )
    conn.execute(
        "INSERT INTO signals (signal_id, researcher_id, created_at, "
        "asset_class, artifact_path, status) VALUES (?, ?, "
        "'2026-01-01T00:00:00Z', 'crypto', '/tmp/x.py', 'approved')",
        (signal_id, agent_id),
    )


def _make_strategy(conn, strategy_id, *, stage, signal_id="sig1"):
    conn.execute(
        "INSERT INTO strategies (strategy_id, parent_signal_id, stage, "
        "artifact_path, created_at) VALUES (?, ?, ?, '/tmp/s.py', "
        "'2026-01-01T00:00:00Z')",
        (strategy_id, signal_id, stage),
    )


def _make_order(conn, cloid, strategy_id, *, side, filled_size, market="BTC",
                 state="filled"):
    conn.execute(
        "INSERT INTO orders (cloid, strategy_id, market, side, order_type, "
        "size, state, filled_size, avg_fill_px, fees_paid, created_at, "
        "updated_at) VALUES (?, ?, ?, ?, 'limit', ?, ?, ?, 100.0, 0.0, "
        "'2026-07-02T00:00:00Z', '2026-07-02T00:00:00Z')",
        (cloid, strategy_id, market, side, filled_size, state, filled_size),
    )


PRICE = {"BTC": 50_000.0, "ETH": 3_000.0}


def _price_lookup(market):
    return PRICE[market]


# ---------------------------------------------------------------------------
# ledger_position_sizes / exchange_position_sizes (pure parsing/aggregation)
# ---------------------------------------------------------------------------

def test_ledger_position_sizes_nets_buy_sell(conn):
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    _make_order(conn, "c2", "S1", side="sell", filled_size=0.4, market="BTC")
    conn.commit()
    sizes = reconciler.ledger_position_sizes(conn, "S1")
    assert sizes == {"BTC": pytest.approx(0.6)}


def test_ledger_position_sizes_ignores_unfilled_orders(conn):
    _make_order(conn, "c1", "S1", side="buy", filled_size=0.0, market="BTC",
                state="sent")
    conn.commit()
    assert reconciler.ledger_position_sizes(conn, "S1") == {}


def test_exchange_position_sizes_parses_user_state():
    fake = FakeHLClient({"0xabc": _asset_positions(("BTC", 0.6), ("ETH", -2.0))})
    sizes = reconciler.exchange_position_sizes(fake, "0xabc")
    assert sizes == {"BTC": pytest.approx(0.6), "ETH": pytest.approx(-2.0)}


def test_exchange_position_sizes_handles_missing_address():
    fake = FakeHLClient({})
    assert reconciler.exchange_position_sizes(fake, "0xnope") == {}


# ---------------------------------------------------------------------------
# reconcile_strategy — clean / small-mismatch / induced-mismatch
# ---------------------------------------------------------------------------

def test_reconcile_clean_case_no_action(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_order(conn, "c1", "S1", side="buy", filled_size=0.6, market="BTC")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions(("BTC", 0.6))})

    results = reconciler.reconcile_strategy(
        conn, fake, strategy_id="S1", sub_account="0xabc",
        price_lookup=_price_lookup)

    assert len(results) == 1
    assert results[0].action == "none"
    stage = conn.execute(
        "SELECT stage FROM strategies WHERE strategy_id = 'S1'"
    ).fetchone()["stage"]
    assert stage == "live_real"
    row = conn.execute("SELECT action FROM reconciliation_log").fetchone()
    assert row["action"] == "none"


def test_reconcile_induced_mismatch_halts_logs_pages(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(reconciler, "alert",
                         lambda sev, title, body: calls.append((sev, title, body)))
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    # Ledger believes 1.0 BTC held; exchange shows 0.0 (e.g. a missed fill
    # or manual close) — delta = 1.0 * $50,000 = $50,000, well over $50.
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions()})

    results = reconciler.reconcile_strategy(
        conn, fake, strategy_id="S1", sub_account="0xabc",
        price_lookup=_price_lookup)

    assert len(results) == 1
    r = results[0]
    assert r.action == "paged"
    assert r.ledger_size == pytest.approx(1.0)
    assert r.exchange_size == pytest.approx(0.0)
    assert r.delta_usd == pytest.approx(50_000.0)

    stage = conn.execute(
        "SELECT stage FROM strategies WHERE strategy_id = 'S1'"
    ).fetchone()["stage"]
    assert stage == "paused"

    log_row = conn.execute("SELECT * FROM reconciliation_log").fetchone()
    assert log_row["action"] == "paged"
    assert log_row["market"] == "BTC"

    assert len(calls) == 1
    assert calls[0][0] == "critical"

    event = conn.execute(
        "SELECT * FROM events_log WHERE type = 'strategy_halted_reconciliation'"
    ).fetchone()
    assert event is not None
    assert event["actor"] == "reconciler"
    assert event["target"] == "S1"


def test_reconcile_small_mismatch_halts_without_paging(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(reconciler, "alert",
                         lambda sev, title, body: calls.append((sev, title, body)))
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    # delta = 0.0005 BTC * $50,000 = $25 — nonzero mismatch, under the $50
    # paging bar.
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions(("BTC", 0.9995))})

    results = reconciler.reconcile_strategy(
        conn, fake, strategy_id="S1", sub_account="0xabc",
        price_lookup=_price_lookup)

    assert results[0].action == "halted_strategy"
    stage = conn.execute(
        "SELECT stage FROM strategies WHERE strategy_id = 'S1'"
    ).fetchone()["stage"]
    assert stage == "paused"
    assert calls == []  # no page below threshold


def test_reconcile_missing_threshold_row_raises(conn):
    conn.execute(
        "DELETE FROM risk_limits WHERE limit_id = 'econ_liveness_drift_usd'")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions()})
    with pytest.raises(RuntimeError):
        reconciler.reconcile_strategy(
            conn, fake, strategy_id="S1", sub_account="0xabc",
            price_lookup=_price_lookup)


def test_reconcile_disabled_threshold_row_raises(conn):
    conn.execute(
        "UPDATE risk_limits SET enabled = 0 "
        "WHERE limit_id = 'econ_liveness_drift_usd'")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions()})
    with pytest.raises(RuntimeError):
        reconciler.reconcile_strategy(
            conn, fake, strategy_id="S1", sub_account="0xabc",
            price_lookup=_price_lookup)


def test_reconcile_multiple_markets_only_flags_mismatched_ones(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_order(conn, "c1", "S1", side="buy", filled_size=0.6, market="BTC")
    _make_order(conn, "c2", "S1", side="buy", filled_size=2.0, market="ETH")
    conn.commit()
    # BTC matches; ETH is fully missing on the exchange (big $ delta).
    fake = FakeHLClient({"0xabc": _asset_positions(("BTC", 0.6))})

    results = reconciler.reconcile_strategy(
        conn, fake, strategy_id="S1", sub_account="0xabc",
        price_lookup=_price_lookup)

    by_market = {r.market: r for r in results}
    assert by_market["BTC"].action == "none"
    assert by_market["ETH"].action == "paged"


def test_reconcile_already_paused_strategy_no_duplicate_halt_event(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="paused")
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions()})

    reconciler.reconcile_strategy(
        conn, fake, strategy_id="S1", sub_account="0xabc",
        price_lookup=_price_lookup)

    n = conn.execute(
        "SELECT COUNT(*) AS n FROM events_log "
        "WHERE type = 'strategy_halted_reconciliation'"
    ).fetchone()["n"]
    assert n == 0  # already paused -> no redundant halt event


# ---------------------------------------------------------------------------
# get_reconciled_positions — Risk Engine read path (always exchange truth)
# ---------------------------------------------------------------------------

def test_get_reconciled_positions_reads_exchange_directly_ignoring_ledger(conn):
    # Ledger says 1.0 BTC; exchange (truth) says 0.3 BTC. The Risk Engine
    # read path must return the exchange's number, not the ledger's.
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions(("BTC", 0.3))})

    positions = reconciler.get_reconciled_positions(
        conn, fake, strategy_id="S1", sub_account="0xabc")

    assert positions == {"BTC": pytest.approx(0.3)}


# ---------------------------------------------------------------------------
# reconcile_all — orchestration across active strategies
# ---------------------------------------------------------------------------

def test_reconcile_all_only_reconciles_active_sub_accounts(conn):
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_strategy(conn, "S2", stage="backtested", signal_id="sig1")
    conn.execute(
        "INSERT INTO capital_allocation (strategy_id, status, sub_account) "
        "VALUES ('S1', 'live', '0xabc')")
    conn.execute(
        "INSERT INTO capital_allocation (strategy_id, status, sub_account) "
        "VALUES ('S2', 'deferred', NULL)")
    _make_order(conn, "c1", "S1", side="buy", filled_size=0.6, market="BTC")
    conn.commit()

    fake_states = {"0xabc": _asset_positions(("BTC", 0.6))}

    def factory(sub_account):
        return FakeHLClient(fake_states)

    results = reconciler.reconcile_all(
        conn, factory, price_lookup=_price_lookup)

    assert set(results.keys()) == {"S1"}
    assert results["S1"][0].action == "none"


# ---------------------------------------------------------------------------
# run_ops_cron — the wired 5-min hook (reconciler + risk/liveness, one entry)
# ---------------------------------------------------------------------------

def test_run_ops_cron_invokes_both_reconciler_and_liveness(conn, monkeypatch):
    """One cron entrypoint, two consumers (P3-ELA wiring addendum on #9):
    reconciliation runs first, then risk.liveness.run_liveness_checks — and
    the liveness position-drift check must see THIS run's freshly-written
    reconciliation_log row in the same tick."""
    monkeypatch.setattr(reconciler, "alert", lambda sev, title, body: None)
    monkeypatch.setattr(liveness, "alert", lambda sev, title, body: None)

    _make_agent_and_signal(conn)
    # S1: induces a reconciliation mismatch (ledger 1.0 BTC, exchange 0.0).
    _make_strategy(conn, "S1", stage="live_real")
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    # S2: live-stage strategy with zero fills ever -> fill-silence breach.
    _make_strategy(conn, "S2", stage="live_simulated")
    conn.execute(
        "INSERT INTO capital_allocation (strategy_id, status, sub_account) "
        "VALUES ('S1', 'live', '0xabc')")
    conn.execute(
        "INSERT INTO capital_allocation (strategy_id, status, sub_account) "
        "VALUES ('S2', 'live', '0xdef')")
    conn.commit()

    fake_states = {
        "0xabc": _asset_positions(),  # exchange shows 0 BTC vs ledger's 1.0
        "0xdef": _asset_positions(),
    }

    def factory(sub_account):
        return FakeHLClient(fake_states)

    result = reconciler.run_ops_cron(
        conn, factory, price_lookup=_price_lookup, now=NOW)

    assert set(result.keys()) == {"reconciliation", "liveness"}

    recon = result["reconciliation"]
    assert recon["S1"][0].action == "paged"
    assert recon["S1"][0].market == "BTC"

    fill_silence = result["liveness"]["fill_silence"]
    assert any(b["strategy_id"] == "S2" for b in fill_silence)

    # Same tick: liveness's position-drift check sees the reconciliation_log
    # row reconcile_all just wrote (ordering — reconciliation runs first).
    position_drift = result["liveness"]["position_drift"]
    assert any(b["market"] == "BTC" for b in position_drift)


# ---------------------------------------------------------------------------
# Episode lifecycle (board #24, RED-first): supersede, auto-resolve,
# alert-once-per-episode.
#
# Lead-decided design: (a) SUPERSEDE — a persisting mismatch with an existing
# unresolved episode row updates that row's ts/delta in place, no new INSERT;
# (b) AUTO-RESOLVE — a subsequent clean reconciliation stamps
# resolved_at/resolution='auto_matched' (the strategy pause stays sticky —
# only human signoff un-pauses, GAP-2); (c) ALERT-ONCE-PER-EPISODE — page on
# first detection, re-page ONLY if |delta_usd| grows >2x since the episode's
# last page.
# ---------------------------------------------------------------------------

def _tick_now(minute):
    return datetime(2026, 7, 2, 12, minute, 0, tzinfo=timezone.utc)


def _tick(conn, fake, minute, strategy_id="S1"):
    return reconciler.reconcile_strategy(
        conn, fake, strategy_id=strategy_id, sub_account="0xabc",
        price_lookup=_price_lookup, now=_tick_now(minute))


def _episode_rows(conn, market="BTC"):
    return conn.execute(
        "SELECT * FROM reconciliation_log WHERE market = ? "
        "AND action != 'none' ORDER BY ts",
        (market,),
    ).fetchall()


def _setup_mismatch(conn, *, exchange_size=0.0):
    """Ledger believes 1.0 BTC; exchange shows `exchange_size`."""
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    conn.commit()
    return FakeHLClient({"0xabc": _asset_positions(("BTC", exchange_size))})


def test_persisting_mismatch_one_row_one_page_then_auto_resolve(
        conn, monkeypatch):
    """THE #24 RED condition: 3 ticks of the same persisting mismatch ->
    exactly 1 unresolved episode row and exactly 1 page; tick 4 finds
    matching sizes -> resolved_at set, resolution='auto_matched'."""
    calls = []
    monkeypatch.setattr(reconciler, "alert",
                        lambda sev, title, body: calls.append(sev))
    fake = _setup_mismatch(conn)  # delta = 1.0 BTC * $50k >> $50 threshold

    for minute in (1, 2, 3):
        _tick(conn, fake, minute)

    rows = _episode_rows(conn)
    assert len(rows) == 1                      # superseded in place
    assert rows[0]["resolved_at"] is None      # episode still open
    assert calls == ["critical"]               # exactly 1 page

    # Tick 4: exchange now matches the ledger -> auto-resolve.
    matched = FakeHLClient({"0xabc": _asset_positions(("BTC", 1.0))})
    _tick(conn, matched, 4)

    rows = _episode_rows(conn)
    assert len(rows) == 1
    assert rows[0]["resolved_at"] is not None
    assert rows[0]["resolution"] == "auto_matched"
    assert calls == ["critical"]               # resolution never re-pages


def test_supersede_updates_ts_and_delta_in_place(conn):
    fake1 = _setup_mismatch(conn, exchange_size=0.9995)  # $25 delta
    _tick(conn, fake1, 1)
    fake2 = FakeHLClient({"0xabc": _asset_positions(("BTC", 0.9990))})
    _tick(conn, fake2, 2)                                # $50 delta

    rows = _episode_rows(conn)
    assert len(rows) == 1
    assert rows[0]["ts"] == _tick_now(2).isoformat(timespec="seconds")
    assert rows[0]["delta_usd"] == pytest.approx(50.0)
    assert rows[0]["exchange_size"] == pytest.approx(0.9990)


def test_repage_only_on_2x_growth_since_last_page(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(reconciler, "alert",
                        lambda sev, title, body: calls.append(sev))
    # Tick 1: $100 delta -> first page.
    fake = _setup_mismatch(conn, exchange_size=0.9980)
    _tick(conn, fake, 1)
    assert len(calls) == 1
    # Tick 2: $150 — grew, but not >2x the $100 baseline -> silent.
    _tick(conn, FakeHLClient(
        {"0xabc": _asset_positions(("BTC", 0.9970))}), 2)
    assert len(calls) == 1
    # Tick 3: $250 > 2 * $100 -> re-page; baseline moves to $250.
    _tick(conn, FakeHLClient(
        {"0xabc": _asset_positions(("BTC", 0.9950))}), 3)
    assert len(calls) == 2
    # Tick 4: $500 == 2 * $250, not strictly greater -> silent.
    _tick(conn, FakeHLClient(
        {"0xabc": _asset_positions(("BTC", 0.9900))}), 4)
    assert len(calls) == 2
    assert len(_episode_rows(conn)) == 1       # one episode row throughout


def test_sub_threshold_episode_pages_on_first_threshold_crossing(
        conn, monkeypatch):
    calls = []
    monkeypatch.setattr(reconciler, "alert",
                        lambda sev, title, body: calls.append(sev))
    # Tick 1: $25 — mismatch below the $50 paging bar -> halt, no page.
    fake = _setup_mismatch(conn, exchange_size=0.9995)
    _tick(conn, fake, 1)
    assert calls == []
    row = _episode_rows(conn)[0]
    assert row["action"] == "halted_strategy"
    # Tick 2: grows to $80 -> the episode's first page fires now.
    _tick(conn, FakeHLClient(
        {"0xabc": _asset_positions(("BTC", 0.9984))}), 2)
    assert calls == ["critical"]
    row = _episode_rows(conn)[0]
    assert row["action"] == "paged"
    assert len(_episode_rows(conn)) == 1


def test_auto_resolve_keeps_strategy_pause_sticky(conn):
    """GAP-2: auto_matched clears the EPISODE, never the pause — only human
    signoff un-pauses a strategy."""
    fake = _setup_mismatch(conn)
    _tick(conn, fake, 1)
    matched = FakeHLClient({"0xabc": _asset_positions(("BTC", 1.0))})
    _tick(conn, matched, 2)

    assert _episode_rows(conn)[0]["resolved_at"] is not None
    stage = conn.execute(
        "SELECT stage FROM strategies WHERE strategy_id = 'S1'"
    ).fetchone()["stage"]
    assert stage == "paused"


def test_new_mismatch_after_resolution_opens_new_episode(conn, monkeypatch):
    calls = []
    monkeypatch.setattr(reconciler, "alert",
                        lambda sev, title, body: calls.append(sev))
    fake_bad = _setup_mismatch(conn)
    fake_good = FakeHLClient({"0xabc": _asset_positions(("BTC", 1.0))})

    _tick(conn, fake_bad, 1)    # episode 1 opens + pages
    _tick(conn, fake_good, 2)   # episode 1 auto-resolves
    _tick(conn, fake_bad, 3)    # a NEW episode -> new row, new page

    rows = _episode_rows(conn)
    assert len(rows) == 2
    assert rows[0]["resolved_at"] is not None
    assert rows[1]["resolved_at"] is None
    assert len(calls) == 2      # one page per episode


def test_episode_key_uses_strategy_id_once_migration_14_lands(conn):
    """Forward-compat runtime check: when reconciliation_log.strategy_id
    exists (migration 14, exec-core lineage), episodes are keyed per
    (strategy_id, market) and the INSERT carries strategy_id — two
    strategies drifting on the same market get separate episodes.

    Migration 14 has since landed, so fresh ledgers already carry the
    column; the ALTER is guarded to stay valid either way."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(reconciliation_log)")}
    if "strategy_id" not in cols:
        conn.execute(
            "ALTER TABLE reconciliation_log ADD COLUMN strategy_id TEXT")
    _make_agent_and_signal(conn)
    _make_strategy(conn, "S1", stage="live_real")
    _make_strategy(conn, "S2", stage="live_real")
    _make_order(conn, "c1", "S1", side="buy", filled_size=1.0, market="BTC")
    _make_order(conn, "c2", "S2", side="buy", filled_size=2.0, market="BTC")
    conn.commit()
    fake = FakeHLClient({"0xabc": _asset_positions()})

    _tick(conn, fake, 1, strategy_id="S1")
    _tick(conn, fake, 2, strategy_id="S2")
    _tick(conn, fake, 3, strategy_id="S1")  # supersedes S1's episode only

    rows = _episode_rows(conn)
    assert len(rows) == 2
    by_sid = {r["strategy_id"]: r for r in rows}
    assert set(by_sid) == {"S1", "S2"}
    assert by_sid["S1"]["ts"] == _tick_now(3).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Board #31a: get_reconciled_positions (the Risk Engine read path) must fail
# LOUD on a structurally unreadable user_state payload — an exchange/SDK
# hiccup returning {} or garbage must never read as "flat" to the Risk
# Engine (flat means breakers see no exposure). The reconcile paths
# (exchange_position_sizes) keep their fail-safe lenient {}: there, empty
# exchange state surfaces as a full-position mismatch, and halt-on-mismatch
# is safe. The asymmetry is deliberate — documented on both functions.
# ---------------------------------------------------------------------------

class TestGetReconciledPositionsFailLoud:
    def test_missing_asset_positions_key_raises(self, conn):
        fake = FakeHLClient({"0xabc": {"marginSummary": {"accountValue": "1"}}})
        with pytest.raises(reconciler.ExchangeStateUnreadable):
            reconciler.get_reconciled_positions(
                conn, fake, strategy_id="S1", sub_account="0xabc")

    def test_none_payload_raises(self, conn):
        class NoneClient:
            def user_state(self, address=None):
                return None
        with pytest.raises(reconciler.ExchangeStateUnreadable):
            reconciler.get_reconciled_positions(
                conn, NoneClient(), strategy_id="S1", sub_account="0xabc")

    def test_non_list_asset_positions_raises(self, conn):
        fake = FakeHLClient({"0xabc": {"assetPositions": "garbage"}})
        with pytest.raises(reconciler.ExchangeStateUnreadable):
            reconciler.get_reconciled_positions(
                conn, fake, strategy_id="S1", sub_account="0xabc")

    def test_malformed_entry_raises(self, conn):
        # Entry present but structurally unreadable (position lacks szi).
        fake = FakeHLClient(
            {"0xabc": {"assetPositions": [{"position": {"coin": "BTC"}}]}})
        with pytest.raises(reconciler.ExchangeStateUnreadable):
            reconciler.get_reconciled_positions(
                conn, fake, strategy_id="S1", sub_account="0xabc")

    def test_empty_list_is_valid_flat(self, conn):
        """A well-formed payload with an empty assetPositions LIST is a real
        answer: genuinely flat. Only structural unreadability raises."""
        fake = FakeHLClient({"0xabc": {"assetPositions": []}})
        assert reconciler.get_reconciled_positions(
            conn, fake, strategy_id="S1", sub_account="0xabc") == {}

    def test_reconcile_path_keeps_fail_safe_empty_dict(self):
        """exchange_position_sizes (feeding reconcile_strategy) deliberately
        stays lenient: unreadable payload -> {} -> full-position mismatch ->
        halt. Halting on garbage is safe there; reading garbage as flat in
        the Risk Engine is not."""
        fake = FakeHLClient({"0xabc": {"no_positions_here": 1}})
        assert reconciler.exchange_position_sizes(fake, "0xabc") == {}
