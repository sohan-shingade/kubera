"""P0.8 — fee_schedule + risk_limits tables (migration 8) + seed_defaults.

Tests-first (CLAUDE.md bug loop). Three feature groups:

(a) Migration 8 structure: fresh DB gets fee_schedule and risk_limits tables
    with the exact columns from KUBERA_V2_DESIGN.md §4 and §2 Risk Schema;
    upgrade path from v7 also gets them.

(b) Seed idempotency: calling seed_defaults twice on the same DB must not
    change any rows (INSERT OR IGNORE); operator-modified values survive
    re-seed.

(c) Exact seed values: HL base fee row matches the verified June 2026 rates;
    risk_limits rows match every threshold from §2 of KUBERA_V2_DESIGN.md.

All tests run on temp DBs. firm/ledger.db is never touched.
"""
from __future__ import annotations

import importlib
import sqlite3
from pathlib import Path

import pytest


@pytest.fixture
def ledger_mod():
    return importlib.import_module("orchestrator.ledger")


@pytest.fixture
def migrations_mod():
    return importlib.import_module("orchestrator.migrations")


@pytest.fixture
def seeds_mod():
    return importlib.import_module("orchestrator.seeds")


@pytest.fixture
def fresh_db(tmp_path, monkeypatch, ledger_mod):
    db_path = tmp_path / "ledger.db"
    monkeypatch.setattr(ledger_mod, "LEDGER_PATH", db_path)
    ledger_mod.init_ledger(path=db_path, seed_rules=False)
    return db_path


# ---------------------------------------------------------------------------
# (a) Migration 8 — table structure
# ---------------------------------------------------------------------------

def test_migration_8_is_registered(migrations_mod):
    """Migration 8 must be appended to MIGRATIONS (append-only list)."""
    versions = [m[0] for m in migrations_mod.MIGRATIONS]
    assert 8 in versions, "migration 8 not registered in MIGRATIONS"
    assert versions == sorted(versions), "MIGRATIONS must stay version-ordered"


def test_fresh_db_has_fee_schedule_table(fresh_db):
    """After init_ledger, fee_schedule table must exist with the design-spec columns."""
    con = sqlite3.connect(fresh_db)
    try:
        # Table must exist
        got = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fee_schedule'"
        ).fetchone()
        assert got, "fee_schedule table not created by migration 8"

        cols = {r[1] for r in con.execute("PRAGMA table_info(fee_schedule)")}
        assert {"venue", "tier", "taker_bps", "maker_bps", "effective_from"} <= cols, (
            f"fee_schedule missing required columns; got {cols}"
        )
    finally:
        con.close()


def test_fresh_db_has_risk_limits_table(fresh_db):
    """After init_ledger, risk_limits table must exist with design-spec columns."""
    con = sqlite3.connect(fresh_db)
    try:
        got = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='risk_limits'"
        ).fetchone()
        assert got, "risk_limits table not created by migration 8"

        cols = {r[1] for r in con.execute("PRAGMA table_info(risk_limits)")}
        # KUBERA_V2_DESIGN.md §2 Risk Schema columns
        assert {"limit_id", "scope", "metric", "threshold", "action",
                "recovery", "enabled"} <= cols, (
            f"risk_limits missing required columns; got {cols}"
        )
    finally:
        con.close()


def test_migration_8_fresh_db_records_version(fresh_db):
    """schema_version must include version 8 after init_ledger (later
    migrations, e.g. Phase 1's 9, may follow — the list stays contiguous)."""
    con = sqlite3.connect(fresh_db)
    try:
        versions = [r[0] for r in con.execute(
            "SELECT version FROM schema_version ORDER BY version"
        )]
    finally:
        con.close()
    assert 8 in versions, f"schema_version missing 8; has {versions}"
    assert versions == list(range(1, max(versions) + 1)), (
        f"expected contiguous 1..{max(versions)}, got {versions}"
    )


def test_migration_8_upgrade_from_v7(tmp_path, migrations_mod, ledger_mod):
    """A DB recorded at migration 7 must advance to 8 when the runner is called.

    Because the new tables are in the canonical SCHEMA (same pattern as every
    other migrated table in this codebase), they exist on any DB built from
    SCHEMA — including a prod-like DB whose schema_version only records 1-7.
    The migration 8 body uses CREATE TABLE IF NOT EXISTS (idempotent), so the
    runner applies version 8 cleanly and both tables remain present.
    """
    db = tmp_path / "pre8.db"
    con = ledger_mod._connect(db)
    try:
        con.executescript(ledger_mod.SCHEMA)
        con.execute(
            "CREATE TABLE IF NOT EXISTS schema_version "
            "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL, description TEXT)"
        )
        for v in range(1, 8):
            con.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at, description) "
                "VALUES (?, '2026-06-11T00:00:00', 'baseline')", (v,)
            )
        con.commit()

        # schema_version must only record 1-7 at this point
        pre_versions = [r[0] for r in con.execute(
            "SELECT version FROM schema_version ORDER BY version"
        )]
        assert pre_versions == list(range(1, 8)), (
            f"precondition: versions 1-7 recorded, got {pre_versions}"
        )

        applied = migrations_mod.run_migrations(con)
    finally:
        con.close()

    assert 8 in applied, f"migration 8 was not applied; applied={applied}"

    # Both tables must exist after upgrade
    con = sqlite3.connect(db)
    try:
        for tbl in ("fee_schedule", "risk_limits"):
            assert con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
            ).fetchone(), f"{tbl} missing after upgrade"
        # version 8 must be recorded
        versions = [r[0] for r in con.execute(
            "SELECT version FROM schema_version ORDER BY version"
        )]
        assert 8 in versions, f"version 8 not in schema_version after upgrade"
    finally:
        con.close()


def test_migration_8_individual_fn_idempotent(tmp_path, migrations_mod, ledger_mod):
    """Running the m008 migration body twice must not raise."""
    db = tmp_path / "idem8.db"
    con = ledger_mod._connect(db)
    try:
        con.executescript(ledger_mod.SCHEMA)
        con.commit()
        fn = next(fn for v, _d, fn in migrations_mod.MIGRATIONS if v == 8)
        fn(con)
        fn(con)  # second run must be a no-op, not raise
        con.commit()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# (b) Seed idempotency
# ---------------------------------------------------------------------------

def test_seed_defaults_is_idempotent(fresh_db, seeds_mod):
    """Calling seed_defaults twice must not duplicate or modify any rows."""
    con = sqlite3.connect(fresh_db)
    try:
        seeds_mod.seed_defaults(con)
        con.commit()
        fee_after_1 = con.execute(
            "SELECT count(*) FROM fee_schedule"
        ).fetchone()[0]
        risk_after_1 = con.execute(
            "SELECT count(*) FROM risk_limits"
        ).fetchone()[0]

        seeds_mod.seed_defaults(con)
        con.commit()
        fee_after_2 = con.execute(
            "SELECT count(*) FROM fee_schedule"
        ).fetchone()[0]
        risk_after_2 = con.execute(
            "SELECT count(*) FROM risk_limits"
        ).fetchone()[0]
    finally:
        con.close()

    assert fee_after_1 == fee_after_2, (
        f"seed_defaults duplicated fee_schedule rows: {fee_after_1} → {fee_after_2}"
    )
    assert risk_after_1 == risk_after_2, (
        f"seed_defaults duplicated risk_limits rows: {risk_after_1} → {risk_after_2}"
    )


def test_operator_modified_risk_limit_survives_reseed(fresh_db, seeds_mod):
    """An operator edit to a risk_limits row must not be overwritten by re-seed.

    INSERT OR IGNORE means the first seed wins; subsequent seeds are no-ops.
    """
    con = sqlite3.connect(fresh_db)
    try:
        seeds_mod.seed_defaults(con)
        con.commit()

        # Operator tightens the daily loss limit
        con.execute(
            "UPDATE risk_limits SET threshold = 1.5 WHERE limit_id = 'daily_loss_halt'"
        )
        con.commit()

        # Re-seed: must NOT restore original value
        seeds_mod.seed_defaults(con)
        con.commit()

        row = con.execute(
            "SELECT threshold FROM risk_limits WHERE limit_id = 'daily_loss_halt'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "daily_loss_halt row vanished after re-seed"
    assert row[0] == 1.5, (
        f"operator edit was overwritten by re-seed: got {row[0]}, expected 1.5"
    )


def test_operator_modified_fee_survives_reseed(fresh_db, seeds_mod):
    """An operator fee override must survive re-seed (INSERT OR IGNORE)."""
    con = sqlite3.connect(fresh_db)
    try:
        seeds_mod.seed_defaults(con)
        con.commit()
        con.execute(
            "UPDATE fee_schedule SET taker_bps = 3.5 "
            "WHERE venue='hyperliquid' AND tier='base' AND effective_from='2026-06-11'"
        )
        con.commit()
        seeds_mod.seed_defaults(con)
        con.commit()
        row = con.execute(
            "SELECT taker_bps FROM fee_schedule "
            "WHERE venue='hyperliquid' AND tier='base' AND effective_from='2026-06-11'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "fee row vanished after re-seed"
    assert row[0] == 3.5, (
        f"operator fee edit was overwritten: got {row[0]}, expected 3.5"
    )


# ---------------------------------------------------------------------------
# (c) Exact seed values
# ---------------------------------------------------------------------------

def test_hl_base_fee_exact_values(fresh_db, seeds_mod):
    """HL base tier fees must be taker_bps=4.5, maker_bps=1.5 (verified Jun 2026).

    Design spec citation: KUBERA_V2_DESIGN.md §4 fill model (line ~2088):
    'HL base tier: taker 0.045%, maker 0.015%, on full notional'
    i.e. 4.5 bps taker, 1.5 bps maker.
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT venue, tier, taker_bps, maker_bps, effective_from "
            "FROM fee_schedule "
            "WHERE venue='hyperliquid' AND tier='base' AND effective_from='2026-06-11'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, (
        "HL base fee row missing (venue='hyperliquid', tier='base', "
        "effective_from='2026-06-11')"
    )
    assert row[2] == 4.5, f"taker_bps: expected 4.5, got {row[2]}"
    assert row[3] == 1.5, f"maker_bps: expected 1.5, got {row[3]}"


def test_risk_limits_seeded_after_init(fresh_db):
    """init_ledger must call seed_defaults, so risk_limits rows appear in a
    freshly-initialized DB even without a manual seed call."""
    con = sqlite3.connect(fresh_db)
    try:
        n = con.execute("SELECT count(*) FROM risk_limits").fetchone()[0]
    finally:
        con.close()
    assert n > 0, "init_ledger did not seed risk_limits rows"


def test_fee_schedule_seeded_after_init(fresh_db):
    """init_ledger must call seed_defaults, so fee_schedule row appears."""
    con = sqlite3.connect(fresh_db)
    try:
        n = con.execute("SELECT count(*) FROM fee_schedule").fetchone()[0]
    finally:
        con.close()
    assert n > 0, "init_ledger did not seed fee_schedule row"


def test_risk_limit_portfolio_daily_loss_halt(fresh_db):
    """Portfolio daily loss > 3% triggers halt_all.

    Design spec citation: §2 Layer 3 table, Priority 2:
    'Portfolio daily loss > 3% → Halt all trading'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, metric, threshold, action FROM risk_limits "
            "WHERE limit_id='daily_loss_halt'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "daily_loss_halt row missing from risk_limits"
    assert row[0] == "portfolio", f"scope: expected 'portfolio', got {row[0]!r}"
    assert row[2] == 3.0, f"threshold: expected 3.0, got {row[2]}"
    assert "halt" in row[3].lower(), f"action should mention halt, got {row[3]!r}"


def test_risk_limit_strategy_max_drawdown(fresh_db):
    """Per-strategy max drawdown < 20% before retire.

    Design spec citations:
    - §2 Layer 3 table, Priority 7: 'Strategy max DD exceeded → Retire'
    - §3b Tiered Tests, Mandatory 3: 'Max drawdown < 20%'
    - §2 Position Sizing formula comment: 'drawdown / 0.20' (hard-codes 20%)
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, metric, threshold, action FROM risk_limits "
            "WHERE limit_id='strategy_max_drawdown'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "strategy_max_drawdown row missing from risk_limits"
    assert row[0] == "strategy", f"scope: expected 'strategy', got {row[0]!r}"
    assert row[2] == 20.0, f"threshold: expected 20.0 (pct), got {row[2]}"


def test_risk_limit_portfolio_cvar(fresh_db):
    """Portfolio CVaR > 5% NAV triggers alert.

    Design spec citation: §2 Layer 2 table:
    'Portfolio CVaR ... Alert if > 5% NAV'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, metric, threshold, action FROM risk_limits "
            "WHERE limit_id='portfolio_cvar_alert'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "portfolio_cvar_alert row missing from risk_limits"
    assert row[0] == "portfolio", f"scope: expected 'portfolio', got {row[0]!r}"
    assert row[2] == 5.0, f"threshold: expected 5.0 (% NAV), got {row[2]}"
    assert row[3] == "alert", f"action: expected 'alert', got {row[3]!r}"


def test_risk_limit_position_limit_pct(fresh_db):
    """Per-strategy position limit default 15% of portfolio.

    Design spec citation: §2 Layer 1 table:
    'Per-strategy position limit ... default 15%'
    Also referenced in §2 Position Sizing formula: 'at 15% position limits'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, metric, threshold FROM risk_limits "
            "WHERE limit_id='position_limit_pct'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "position_limit_pct row missing"
    assert row[0] == "portfolio", f"scope: expected 'portfolio', got {row[0]!r}"
    assert row[2] == 15.0, f"threshold: expected 15.0 (pct), got {row[2]}"


def test_risk_limit_correlation_gate(fresh_db):
    """Pairwise return correlation gate: 0.4 hard reject.

    Design spec citation: §2 Layer 1 table (CANONICAL):
    'Return correlation gate ... > 0.4 = hard reject'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, metric, threshold, action FROM risk_limits "
            "WHERE limit_id='correlation_gate'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "correlation_gate row missing"
    assert row[2] == 0.4, f"threshold: expected 0.4, got {row[2]}"
    assert "reject" in row[3].lower() or "halt" in row[3].lower(), (
        f"action should mention reject/halt, got {row[3]!r}"
    )


def test_risk_limit_margin_utilization(fresh_db):
    """Margin utilization must stay < 60%.

    Design spec citation: §2 Layer 1 table:
    'Margin utilization ... < 60%'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold FROM risk_limits "
            "WHERE limit_id='margin_utilization_max'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "margin_utilization_max row missing"
    assert row[1] == 60.0, f"threshold: expected 60.0 (pct), got {row[1]}"


def test_risk_limit_funding_bleed(fresh_db):
    """Funding bleed auto-pause at > -2% NAV/month.

    Design spec citation: §2 Crypto-Perp Specific Risk table:
    'Funding bleed ... > -2% NAV/month → Auto-pause'
    Also §2 Layer 2: 'Funding rate exposure ... Auto-pause if > -2% NAV/month'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, metric, threshold, action FROM risk_limits "
            "WHERE limit_id='funding_bleed_monthly'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "funding_bleed_monthly row missing"
    assert row[2] == 2.0, f"threshold: expected 2.0 (pct NAV/month), got {row[2]}"
    assert "pause" in row[3].lower(), f"action should mention pause, got {row[3]!r}"


def test_risk_limit_funding_spike(fresh_db):
    """Funding spike > 0.5%/hr reduces exposure 50%.

    Design spec citation: §2 Layer 3 table, Priority 6:
    'Funding spike (> 0.5%/hr) → Reduce exposure 50%'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold, action FROM risk_limits "
            "WHERE limit_id='funding_spike_reduce'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "funding_spike_reduce row missing"
    assert row[1] == 0.5, f"threshold: expected 0.5 (%/hr), got {row[1]}"
    assert "reduce" in row[2].lower(), f"action should mention reduce, got {row[2]!r}"


def test_risk_limit_stale_price(fresh_db):
    """Stale price > 60s halts the pair.

    Design spec citation: §2 Layer 3 table, Priority 8:
    'Stale price (> 60s) → Halt pair'
    Also §2 Crypto-Perp table: 'Stale price ... Last update age > 60s → Halt pair'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold, action FROM risk_limits "
            "WHERE limit_id='stale_price_halt'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "stale_price_halt row missing"
    assert row[1] == 60.0, f"threshold: expected 60.0 (seconds), got {row[1]}"
    assert "halt" in row[2].lower(), f"action should mention halt, got {row[2]!r}"


def test_risk_limit_usdc_depeg_reduce(fresh_db):
    """USDC depeg > 2% reduces all positions 50%.

    Design spec citation: §2 Layer 3, Priority 4:
    'USDC depeg > 2% → Reduce all positions 50%'
    Also §2 Crypto-Perp table: 'USDC depeg ... > 2% → Reduce all 50%'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold, action FROM risk_limits "
            "WHERE limit_id='usdc_depeg_reduce'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "usdc_depeg_reduce row missing"
    assert row[1] == 2.0, f"threshold: expected 2.0 (% deviation), got {row[1]}"
    assert "reduce" in row[2].lower(), f"action should mention reduce, got {row[2]!r}"


def test_risk_limit_usdc_depeg_alert(fresh_db):
    """USDC peg alert at > 0.5% deviation.

    Design spec citation: §2 Layer 2 table:
    'USDC peg ... Alert > 0.5%, breaker > 2%'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold, action FROM risk_limits "
            "WHERE limit_id='usdc_depeg_alert'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "usdc_depeg_alert row missing"
    assert row[1] == 0.5, f"threshold: expected 0.5 (% deviation), got {row[1]}"
    assert row[2] == "alert", f"action: expected 'alert', got {row[2]!r}"


def test_risk_limit_rolling_sharpe_pause(fresh_db):
    """Rolling Sharpe auto-pause threshold seeded — never a code constant.

    Design spec citations:
    - §2 Layer 2 table: 'Rolling Sharpe | 30d/60d/90d windows |
      Auto-pause if < 0' → threshold 0.0, action pause
    - §3 strategy states ('paused'): 'entered on auto-pause triggers
      (rolling Sharpe < 0, ...); exit requires human signoff'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold, action, recovery, enabled FROM risk_limits "
            "WHERE limit_id='rolling_sharpe_pause'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "rolling_sharpe_pause row missing from risk_limits"
    assert row[0] == "strategy", f"scope: expected 'strategy', got {row[0]!r}"
    assert row[1] == 0.0, f"threshold: expected 0.0 (Sharpe), got {row[1]}"
    assert row[2] == "pause", f"action: expected 'pause', got {row[2]!r}"
    assert "human" in row[3].lower(), (
        f"recovery should require human signoff, got {row[3]!r}"
    )
    assert row[4] == 1, f"enabled: expected 1, got {row[4]}"


def test_risk_limit_liquidation_proximity(fresh_db):
    """Distance to liquidation < 3x 24h ATR triggers reduce 50%.

    Design spec citation: §2 Layer 2:
    'Liquidation distance ... Reduce 50% if < 3x 24h ATR'
    Also §2 Margin Model: 'distance-to-liquidation > 3 × 24h ATR'
    Also §2 Crypto-Perp: 'Liquidation proximity ... < 3x 24h ATR → Reduce 50%'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold, action FROM risk_limits "
            "WHERE limit_id='liquidation_proximity_reduce'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "liquidation_proximity_reduce row missing"
    assert row[1] == 3.0, f"threshold: expected 3.0 (x ATR multiple), got {row[1]}"
    assert "reduce" in row[2].lower(), f"action should mention reduce, got {row[2]!r}"


def test_risk_limit_theme_concentration(fresh_db):
    """Theme concentration: max 3 strategies per category.

    Design spec citation: §2 Layer 1 table:
    'Theme concentration ... default 3'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold FROM risk_limits "
            "WHERE limit_id='theme_concentration_max'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "theme_concentration_max row missing"
    assert row[1] == 3.0, f"threshold: expected 3.0 (strategies), got {row[1]}"


def test_risk_limit_max_notional_usd(fresh_db):
    """Per-strategy max notional default $2,000 at bootstrap.

    Design spec citation: §2 Layer 1 table:
    'Per-strategy max notional ... default $2,000 at bootstrap'
    """
    con = sqlite3.connect(fresh_db)
    try:
        row = con.execute(
            "SELECT scope, threshold FROM risk_limits "
            "WHERE limit_id='max_notional_usd'"
        ).fetchone()
    finally:
        con.close()

    assert row is not None, "max_notional_usd row missing"
    assert row[1] == 2000.0, f"threshold: expected 2000.0 (USD), got {row[1]}"


# ---------------------------------------------------------------------------
# Migration count — at least 8 (P0.8), contiguous (later epics append)
# ---------------------------------------------------------------------------

def test_migration_count_is_8(migrations_mod):
    """MIGRATIONS must contain versions 1..8 (P0.8) and stay contiguous;
    later epics (e.g. Phase 1 migration 9) append, never renumber."""
    versions = [m[0] for m in migrations_mod.MIGRATIONS]
    assert len(versions) >= 8, f"expected >= 8 migrations, got {len(versions)}: {versions}"
    assert versions == list(range(1, len(versions) + 1)), (
        f"expected contiguous [1..{len(versions)}], got {versions}"
    )
