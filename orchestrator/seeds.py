"""Default seed data for fee_schedule and risk_limits tables (P0.8).

Called by init_ledger after migrations.  All inserts are INSERT OR IGNORE so
operator edits survive re-seed.

Design spec citations for every value are in the comments below.
"""
from __future__ import annotations

import sqlite3


# ---------------------------------------------------------------------------
# fee_schedule defaults
# ---------------------------------------------------------------------------
# KUBERA_V2_DESIGN.md §4 fill model (line ~2088):
#   "HL base tier: taker 0.045%, maker 0.015%, on full notional"
#   i.e. 4.5 bps taker, 1.5 bps maker.
# effective_from = 2026-06-11 (verified June 2026 at bootstrap).
_FEE_DEFAULTS = [
    {
        "venue": "hyperliquid",
        "tier": "base",
        "taker_bps": 4.5,
        "maker_bps": 1.5,
        "effective_from": "2026-06-11",
    },
]


# ---------------------------------------------------------------------------
# risk_limits defaults
# ---------------------------------------------------------------------------
# Every threshold in §2 Risk Engine (KUBERA_V2_DESIGN.md) seeded as a row.
# "no 'configurable' without a value" — design mandate (line ~2872).
#
# Column meanings (§2 Risk Schema):
#   limit_id   : machine-readable key
#   scope      : 'portfolio' | 'strategy' | 'venue'
#   metric     : human-readable metric name
#   threshold  : numeric value; units documented in comments
#   action     : what the engine does when the limit fires
#   recovery   : explicit un-trigger condition (GAP-2)
#   enabled    : 1 = active; operator may disable individual limits
_RISK_DEFAULTS = [
    # --- L1 Pre-Trade Constraints (§2 Layer 1) ---

    # §2 Layer 1 table: "Per-strategy position limit ... default 15%"
    # Also §2 Position Sizing: "at 15% position limits"
    {
        "limit_id": "position_limit_pct",
        "scope": "portfolio",
        "metric": "per_strategy_position_pct",
        "threshold": 15.0,
        "action": "reject",
        "recovery": "reduce position to within limit",
        "enabled": 1,
    },
    # §2 Layer 1 table: "Per-strategy max notional ... default $2,000 at bootstrap"
    {
        "limit_id": "max_notional_usd",
        "scope": "portfolio",
        "metric": "per_strategy_notional_usd",
        "threshold": 2000.0,
        "action": "reject",
        "recovery": "reduce notional below limit",
        "enabled": 1,
    },
    # §2 Layer 1 table (CANONICAL): "Return correlation gate ... > 0.4 = hard reject"
    {
        "limit_id": "correlation_gate",
        "scope": "portfolio",
        "metric": "pairwise_return_correlation",
        "threshold": 0.4,
        "action": "hard_reject",
        "recovery": "strategy retired or correlation drops below threshold",
        "enabled": 1,
    },
    # §2 Layer 1 table: "Theme concentration ... default 3"
    {
        "limit_id": "theme_concentration_max",
        "scope": "portfolio",
        "metric": "strategies_per_category",
        "threshold": 3.0,
        "action": "reject",
        "recovery": "active count in category drops below limit",
        "enabled": 1,
    },
    # §2 Layer 1 table: "Margin utilization ... < 60%"
    {
        "limit_id": "margin_utilization_max",
        "scope": "portfolio",
        "metric": "margin_used_pct",
        "threshold": 60.0,
        "action": "reject",
        "recovery": "margin utilization drops below threshold",
        "enabled": 1,
    },

    # --- L2 Real-Time Monitoring (§2 Layer 2) ---

    # §2 Layer 2 table: "Portfolio CVaR ... Alert if > 5% NAV"
    {
        "limit_id": "portfolio_cvar_alert",
        "scope": "portfolio",
        "metric": "cvar_99_1d_pct_nav",
        "threshold": 5.0,
        "action": "alert",
        "recovery": "CVaR drops below threshold",
        "enabled": 1,
    },
    # §2 Layer 2 table: "Funding rate exposure ... Auto-pause if > -2% NAV/month"
    # Also §2 Crypto-Perp table: "Funding bleed ... > -2% NAV/month → Auto-pause"
    {
        "limit_id": "funding_bleed_monthly",
        "scope": "portfolio",
        "metric": "cumulative_funding_pnl_pct_nav_monthly",
        "threshold": 2.0,
        "action": "pause",
        "recovery": "funding turns positive or operator manual resume",
        "enabled": 1,
    },
    # §2 Layer 2 table: "Rolling Sharpe ... 30d/60d/90d windows ...
    # Auto-pause if < 0"
    # Recovery per §3 strategy states ('paused'): "entered on auto-pause
    # triggers (rolling Sharpe < 0, ...); exit requires human signoff"
    {
        "limit_id": "rolling_sharpe_pause",
        "scope": "strategy",
        "metric": "rolling_sharpe_30_60_90d",
        "threshold": 0.0,
        "action": "pause",
        "recovery": "human signoff to re-enable",
        "enabled": 1,
    },
    # §2 Layer 2 table: "Liquidation distance ... Reduce 50% if < 3x 24h ATR"
    # Also §2 Margin Model: "distance-to-liquidation > 3 × 24h ATR"
    # Also §2 Crypto-Perp: "Liquidation proximity < 3x 24h ATR → Reduce 50%"
    {
        "limit_id": "liquidation_proximity_reduce",
        "scope": "strategy",
        "metric": "liq_distance_atr_multiple",
        "threshold": 3.0,
        "action": "reduce_50pct",
        "recovery": "liquidation distance > 3x ATR",
        "enabled": 1,
    },
    # §2 Layer 2 table: "USDC peg ... Alert > 0.5%"
    {
        "limit_id": "usdc_depeg_alert",
        "scope": "venue",
        "metric": "usdc_usd_deviation_pct",
        "threshold": 0.5,
        "action": "alert",
        "recovery": "peg within 0.5% for 4hrs",
        "enabled": 1,
    },

    # --- L3 Circuit Breakers (§2 Layer 3) ---

    # §2 Layer 3 table, Priority 2: "Portfolio daily loss > 3% → Halt all trading"
    {
        "limit_id": "daily_loss_halt",
        "scope": "portfolio",
        "metric": "daily_loss_pct_nav",
        "threshold": 3.0,
        "action": "halt_all",
        "recovery": "next calendar day + human un-halt",
        "enabled": 1,
    },
    # §2 Layer 3 table, Priority 4: "USDC depeg > 2% → Reduce all positions 50%"
    # Also §2 Crypto-Perp table: "USDC depeg ... > 2% → Reduce all 50%"
    {
        "limit_id": "usdc_depeg_reduce",
        "scope": "venue",
        "metric": "usdc_usd_deviation_pct",
        "threshold": 2.0,
        "action": "reduce_50pct",
        "recovery": "peg within 0.5% for 4hrs + human confirm",
        "enabled": 1,
    },
    # §2 Layer 3 table, Priority 6: "Funding spike (> 0.5%/hr) → Reduce exposure 50%"
    {
        "limit_id": "funding_spike_reduce",
        "scope": "portfolio",
        "metric": "funding_rate_pct_per_hr",
        "threshold": 0.5,
        "action": "reduce_50pct",
        "recovery": "funding within 1 sigma (30d hourly) for 4hrs",
        "enabled": 1,
    },
    # §2 Layer 3 table, Priority 7: "Strategy max DD exceeded → Retire"
    # Also §3b Mandatory Test 3: "Max drawdown < 20%"
    # Also §2 Position Sizing formula: "drawdown / 0.20" (hard-codes 20%)
    {
        "limit_id": "strategy_max_drawdown",
        "scope": "strategy",
        "metric": "drawdown_from_hwm_pct",
        "threshold": 20.0,
        "action": "retire",
        "recovery": "no auto-recovery (dead)",
        "enabled": 1,
    },
    # §2 Layer 3 table, Priority 8: "Stale price (> 60s) → Halt pair"
    # Also §2 Crypto-Perp table: "Stale price ... > 60s → Halt pair"
    {
        "limit_id": "stale_price_halt",
        "scope": "venue",
        "metric": "price_age_seconds",
        "threshold": 60.0,
        "action": "halt_pair",
        "recovery": "fresh price received",
        "enabled": 1,
    },

    # --- Economic-liveness alerts (P3-ELA; KUBERA_V2_IMPL_PLAN.md D-8) ---
    # "running bot != trading bot" — process-health monitoring misses this
    # failure class. risk/liveness.py consumes these three rows.

    # D-8: "no fills in N hours while strategies live (N configurable, seed
    # 6h)". Escalates to a page (critical alert) at 2x this window.
    {
        "limit_id": "econ_liveness_silence_hours",
        "scope": "portfolio",
        "metric": "hours_since_last_fill",
        "threshold": 6.0,
        "action": "alert",
        "recovery": "a fill is observed for the strategy",
        "enabled": 1,
    },
    # D-8: "position drift vs ledger (reconciler output)". Alert threshold
    # matches the design's reconciliation-mismatch paging bar (§2 Alerting:
    # "page now = ... reconciliation mismatch > $50", line ~2792).
    {
        "limit_id": "econ_liveness_drift_usd",
        "scope": "portfolio",
        "metric": "reconciliation_delta_usd",
        "threshold": 50.0,
        "action": "alert",
        "recovery": "reconciliation_log row resolved",
        "enabled": 1,
    },
    # D-8: "fee-rate drift: observed fee rate from fill history diverges
    # >20% from fee_schedule assumption".
    {
        "limit_id": "econ_liveness_fee_drift_pct",
        "scope": "portfolio",
        "metric": "fee_rate_drift_pct",
        "threshold": 20.0,
        "action": "alert",
        "recovery": "observed fee rate returns within threshold",
        "enabled": 1,
    },

    # --- 3-Leg Deadman, leg 3 (P3-DM; KUBERA_V2_DESIGN.md §2b "3-Leg
    # Deadman", line ~1291): "positions <= $500 notional may ride until
    # human intervention; above that, the degraded-mode loop ... flattens
    # via reduce-only IOC". execution/deadman.py reads this row rather than
    # hardcoding $500.
    {
        "limit_id": "position_ride_notional_usd",
        "scope": "strategy",
        "metric": "position_notional_usd",
        "threshold": 500.0,
        "action": "ride_below_flatten_above",
        "recovery": "human intervention, or position notional drops back "
                     "at/under threshold",
        "enabled": 1,
    },
]


def seed_defaults(conn: sqlite3.Connection) -> None:
    """Insert default fee_schedule and risk_limits rows (idempotent).

    Uses INSERT OR IGNORE so operator edits survive re-seed.  This function
    is called by init_ledger after migrations have created the tables.
    """
    for row in _FEE_DEFAULTS:
        conn.execute(
            "INSERT OR IGNORE INTO fee_schedule "
            "(venue, tier, taker_bps, maker_bps, effective_from) "
            "VALUES (:venue, :tier, :taker_bps, :maker_bps, :effective_from)",
            row,
        )

    for row in _RISK_DEFAULTS:
        conn.execute(
            "INSERT OR IGNORE INTO risk_limits "
            "(limit_id, scope, metric, threshold, action, recovery, enabled) "
            "VALUES (:limit_id, :scope, :metric, :threshold, :action, :recovery, :enabled)",
            row,
        )
