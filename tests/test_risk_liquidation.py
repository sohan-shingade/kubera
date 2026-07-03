"""Board #25 — liquidation-distance monitor (design §2 Layer 2; RED-first).

#10 found NO implementation existed despite §2 L2 requiring it. Covers:

(a) deterministic isolated-margin liq price per HL's maintenance = half the
    initial margin at max leverage rule. The invariant proven (both sides):
    at the returned price, remaining isolated equity EXACTLY equals the
    maintenance margin requirement — the definition of liquidation.
(b) 24h ATR from the existing market-data store (datax candles schema).
(c) check_liquidation_distance(): breach with action='reduce_50pct' when
    the mark is within atr_multiple (3x default) * ATR of the liq price —
    synthetic positions just-inside/just-outside on BOTH sides.
(d) wired into execution/risk_wiring.py's shared per-event check path.

All DB writes go to temp files (tmp_path); firm/*.db never touched. No
network calls anywhere.
"""
from __future__ import annotations

import importlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

liquidation = importlib.import_module("risk.liquidation")

# Shared synthetic position: long 1 BTC @ $50k, $5k isolated margin (10x),
# max leverage 50 -> maintenance rate l = 1/(2*50) = 1%.
ENTRY = 50_000.0
MARGIN = 5_000.0
MAX_LEV = 50.0
# liq = entry - margin_available / size / (1 - l)
#     = 50_000 - (5_000 - 500) / (1 - 0.01) = 45_454.5454...
LONG_LIQ = 50_000.0 - (MARGIN - 500.0) / 0.99
# short: liq = entry + margin_available / size / (1 + l) = 54_455.4455...
SHORT_LIQ = 50_000.0 + (MARGIN - 500.0) / 1.01


# ---------------------------------------------------------------------------
# (a) liquidation_price — the maintenance-margin identity
# ---------------------------------------------------------------------------

def test_liq_price_long_equity_equals_maintenance_at_liq():
    liq = liquidation.liquidation_price(
        entry_price=ENTRY, position_size=1.0,
        isolated_margin=MARGIN, max_leverage=MAX_LEV)
    assert liq == pytest.approx(LONG_LIQ)
    # Identity: equity at liq == maintenance margin requirement at liq.
    equity_at_liq = MARGIN - (ENTRY - liq) * 1.0
    maintenance_at_liq = (1.0 / (2.0 * MAX_LEV)) * 1.0 * liq
    assert equity_at_liq == pytest.approx(maintenance_at_liq)


def test_liq_price_short_equity_equals_maintenance_at_liq():
    liq = liquidation.liquidation_price(
        entry_price=ENTRY, position_size=-1.0,
        isolated_margin=MARGIN, max_leverage=MAX_LEV)
    assert liq == pytest.approx(SHORT_LIQ)
    equity_at_liq = MARGIN - (liq - ENTRY) * 1.0
    maintenance_at_liq = (1.0 / (2.0 * MAX_LEV)) * 1.0 * liq
    assert equity_at_liq == pytest.approx(maintenance_at_liq)


def test_liq_price_long_is_below_entry_and_short_above():
    long_liq = liquidation.liquidation_price(
        entry_price=ENTRY, position_size=2.0,
        isolated_margin=MARGIN, max_leverage=MAX_LEV)
    short_liq = liquidation.liquidation_price(
        entry_price=ENTRY, position_size=-2.0,
        isolated_margin=MARGIN, max_leverage=MAX_LEV)
    assert long_liq < ENTRY < short_liq


def test_liq_price_zero_size_raises():
    with pytest.raises(ValueError):
        liquidation.liquidation_price(
            entry_price=ENTRY, position_size=0.0,
            isolated_margin=MARGIN, max_leverage=MAX_LEV)


# ---------------------------------------------------------------------------
# (b) atr_24h from the market-data store
# ---------------------------------------------------------------------------

def _md_conn(tmp_path):
    store = importlib.import_module("datax.store")
    conn = store.connect(tmp_path / "market_data.db")
    store.init_schema(conn)
    return conn


def _seed_candles(conn, coin="BTC", n=30, start_ms=1_753_956_000_000):
    """n hourly candles with constant true range 100: high=lo+100 and no
    gaps vs previous close (close centered), so ATR == 100 exactly."""
    for i in range(n):
        base = 50_000.0
        conn.execute(
            "INSERT INTO candles (coin, interval, t_open, open, high, low, "
            "close, volume, trade_count) VALUES (?, '1h', ?, ?, ?, ?, ?, 1, 1)",
            (coin, start_ms + i * 3_600_000,
             base, base + 50.0, base - 50.0, base),
        )
    conn.commit()


def test_atr_24h_constant_true_range(tmp_path):
    conn = _md_conn(tmp_path)
    _seed_candles(conn)
    atr = liquidation.atr_24h(conn, "BTC")
    assert atr == pytest.approx(100.0)


def test_atr_24h_respects_now_cutoff(tmp_path):
    conn = _md_conn(tmp_path)
    _seed_candles(conn, n=30)
    # A later candle with a huge range would distort ATR if not cut off.
    conn.execute(
        "INSERT INTO candles (coin, interval, t_open, open, high, low, "
        "close, volume, trade_count) VALUES ('BTC', '1h', ?, 50000, 90000, "
        "10000, 50000, 1, 1)",
        (1_753_956_000_000 + 40 * 3_600_000,))
    conn.commit()
    cutoff = datetime.fromtimestamp(
        (1_753_956_000_000 + 29 * 3_600_000) / 1000.0, tz=timezone.utc)
    atr = liquidation.atr_24h(conn, "BTC", now=cutoff)
    assert atr == pytest.approx(100.0)


def test_atr_24h_insufficient_data_returns_none(tmp_path):
    conn = _md_conn(tmp_path)
    _seed_candles(conn, n=1)
    assert liquidation.atr_24h(conn, "BTC") is None
    assert liquidation.atr_24h(conn, "NOPE") is None


# ---------------------------------------------------------------------------
# (c) check_liquidation_distance — just-inside / just-outside, both sides
# ---------------------------------------------------------------------------

def _pos(size, strategy_id="S1"):
    return {"strategy_id": strategy_id, "market": "BTC",
            "position_size": size, "entry_price": ENTRY,
            "isolated_margin": MARGIN, "max_leverage": MAX_LEV}


def _check(size, atr, mark=ENTRY):
    return liquidation.check_liquidation_distance(
        [_pos(size)],
        price_lookup=lambda m: mark,
        atr_lookup=lambda m: atr,
    )


def test_long_just_inside_3x_atr_breaches():
    # distance = 50_000 - 45_454.55 = 4_545.45; 3 * 1_600 = 4_800 > distance.
    breaches = _check(1.0, atr=1_600.0)
    assert len(breaches) == 1
    b = breaches[0]
    assert b["action"] == "reduce_50pct"
    assert b["market"] == "BTC"
    assert b["strategy_id"] == "S1"
    assert b["liq_price"] == pytest.approx(LONG_LIQ)
    assert b["distance_usd"] == pytest.approx(ENTRY - LONG_LIQ)


def test_long_just_outside_3x_atr_is_clean():
    # 3 * 1_500 = 4_500 < 4_545.45 -> no breach.
    assert _check(1.0, atr=1_500.0) == []


def test_short_just_inside_3x_atr_breaches():
    # short distance = 54_455.45 - 50_000 = 4_455.45; 3 * 1_500 = 4_500.
    breaches = _check(-1.0, atr=1_500.0)
    assert len(breaches) == 1
    assert breaches[0]["action"] == "reduce_50pct"
    assert breaches[0]["liq_price"] == pytest.approx(SHORT_LIQ)


def test_short_just_outside_3x_atr_is_clean():
    # 3 * 1_480 = 4_440 < 4_455.45 -> no breach.
    assert _check(-1.0, atr=1_480.0) == []


def test_mark_past_liquidation_always_breaches():
    # Long marked below its liq price: distance negative -> breach even
    # with a tiny ATR.
    breaches = _check(1.0, atr=1.0, mark=45_000.0)
    assert len(breaches) == 1
    assert breaches[0]["distance_usd"] < 0


def test_zero_size_and_missing_atr_are_skipped():
    assert _check(0.0, atr=1_600.0) == []
    assert liquidation.check_liquidation_distance(
        [_pos(1.0)], price_lookup=lambda m: ENTRY,
        atr_lookup=lambda m: None) == []


# ---------------------------------------------------------------------------
# (d) wired into execution/risk_wiring.py per-event checks
# ---------------------------------------------------------------------------

def test_risk_wiring_runs_liq_check_on_fill(tmp_path, monkeypatch):
    wiring_mod = importlib.import_module("execution.risk_wiring")
    breakers = importlib.import_module("risk.breakers")
    alerts_mod = importlib.import_module("orchestrator.alerts")
    monkeypatch.setattr(breakers, "alert", lambda *a: None)
    pages = []
    monkeypatch.setattr(alerts_mod, "alert",
                        lambda sev, title, body: pages.append((sev, title)))

    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    snap = wiring_mod.PortfolioSnapshot(
        daily_loss_pct=0.0, venue_outage=False, usdc_deviation_pct=0.0,
        oi_drop_pct_1h=0.0, funding_rate_pct_per_hr=0.0)
    wiring = wiring_mod.RiskEventWiring(
        conn,
        halt_file=Path("/nonexistent/does-not-exist/HALT"),
        portfolio_snapshot_fn=lambda: snap,
        liq_positions_fn=lambda: [_pos(1.0)],
        liq_price_lookup=lambda m: ENTRY,
        liq_atr_lookup=lambda m: 1_600.0,  # just-inside -> breach
    )
    wiring.on_fill({})  # per-event check path

    assert any("liquidation" in title.lower() for sev, title in pages)
    assert all(sev == "critical" for sev, title in pages
               if "liquidation" in title.lower())
    conn.close()


def test_risk_wiring_liq_check_unconfigured_is_noop(tmp_path, monkeypatch):
    """No liq_positions_fn (pre-live wiring) -> on_fill must not page or
    crash."""
    wiring_mod = importlib.import_module("execution.risk_wiring")
    breakers = importlib.import_module("risk.breakers")
    alerts_mod = importlib.import_module("orchestrator.alerts")
    monkeypatch.setattr(breakers, "alert", lambda *a: None)
    pages = []
    monkeypatch.setattr(alerts_mod, "alert",
                        lambda sev, title, body: pages.append(title))

    ledger_mod = importlib.import_module("orchestrator.ledger")
    db_path = tmp_path / "ledger.db"
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    snap = wiring_mod.PortfolioSnapshot(
        daily_loss_pct=0.0, venue_outage=False, usdc_deviation_pct=0.0,
        oi_drop_pct_1h=0.0, funding_rate_pct_per_hr=0.0)
    wiring = wiring_mod.RiskEventWiring(
        conn,
        halt_file=Path("/nonexistent/does-not-exist/HALT"),
        portfolio_snapshot_fn=lambda: snap,
    )
    wiring.on_fill({})
    assert not any("liquidation" in t.lower() for t in pages)
    conn.close()
