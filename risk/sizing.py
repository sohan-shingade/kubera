"""E9 — position sizing + executable rounding (KUBERA_V2_DESIGN.md §2 Position Sizing).

Pure math, zero LLM, zero DB. Three pieces:

  - target_size: primary path — volatility targeting
    (target_vol / realized_vol * capital_allocation), leverage capped when
    realized_vol collapses toward zero (default 3x per §2 Margin Model:
    "default 3x, max 5x").
  - round_to_executable: resolves 2026-06-10 audit 3.1 — floor raw USD size to
    the venue size_step grid, skip deltas whose notional lands below the venue
    minimum ($10 on HL). Without this, vol-targeting on a small book emits
    unexecutable $5 deltas and realized vol drifts from target.
  - DriftAccumulator: tracks per-strategy cumulative skipped/unrounded drift;
    triggers a rebalance when |drift| > max($10, 0.5% of book); reset on
    execution.

Secondary path: kelly_size — fractional Kelly per §2 pseudocode, hard-gated by
trade count (>= 100 live trades). UNUSED until live history exists; callers get
None below the gate and must fall back to target_size.

Callers pass thresholds/params from their config sources (e.g. kelly_fraction
is a capital_allocation lookup, never hardcoded here).
"""
from __future__ import annotations

import math


def target_size(
    target_vol: float,
    realized_vol: float,
    capital_allocation: float,
    max_leverage: float = 3.0,
) -> float:
    """Primary sizing: vol targeting, leverage-capped.

    raw_size = target_vol / realized_vol * capital_allocation, with the
    leverage ratio (target_vol / realized_vol) capped at ``max_leverage``.
    realized_vol <= 0 (degenerate/missing history) hits the cap rather than
    emitting an infinite size.
    """
    if realized_vol <= 0.0:
        leverage = max_leverage
    else:
        leverage = min(target_vol / realized_vol, max_leverage)
    return leverage * capital_allocation


def round_to_executable(
    raw_size_usd: float,
    price: float,
    size_step: float,
    min_order_notional: float = 10.0,
) -> float:
    """Round a raw USD delta to an executable size in venue units.

    Floors |raw_size_usd| / price to the size_step grid (never rounds
    magnitude up), preserves sign. If the resulting delta notional is below
    min_order_notional the order is unexecutable → returns 0.0 (skip; the
    caller records the skipped delta in a DriftAccumulator).
    """
    if price <= 0.0:
        raise ValueError(f"price must be positive, got {price}")
    if size_step <= 0.0:
        raise ValueError(f"size_step must be positive, got {size_step}")

    units = abs(raw_size_usd) / price
    # Epsilon-snapped floor: an fp quotient like 2.9999999999999996 for an
    # exactly-on-grid input must floor to 3 steps, not 2.
    n_steps = math.floor(units / size_step + 1e-9)
    size = n_steps * size_step
    if size * price < min_order_notional:
        return 0.0
    return math.copysign(size, raw_size_usd)


class DriftAccumulator:
    """Per-strategy cumulative skipped/unrounded drift, in USD.

    Every sizing decision records (raw target delta − executed notional); the
    difference accumulates as drift. When |drift| exceeds
    max($10, 0.5% of book value) a rebalance is due. Executing the rebalance
    resets the strategy's drift to zero.
    """

    def __init__(
        self,
        min_drift_usd: float = 10.0,
        drift_pct_of_book: float = 0.005,
    ) -> None:
        self.min_drift_usd = min_drift_usd
        self.drift_pct_of_book = drift_pct_of_book
        self._drift: dict[str, float] = {}

    def record(
        self,
        strategy_id: str,
        raw_size_usd: float,
        executed_notional_usd: float,
    ) -> float:
        """Accumulate the delta between intended and executed notional.

        Returns the strategy's new cumulative drift. Value is conserved
        exactly: drift == Σ (raw − executed) over recorded decisions.
        """
        delta = raw_size_usd - executed_notional_usd
        self._drift[strategy_id] = self._drift.get(strategy_id, 0.0) + delta
        return self._drift[strategy_id]

    def drift(self, strategy_id: str) -> float:
        """Current cumulative drift for a strategy (0.0 if never recorded)."""
        return self._drift.get(strategy_id, 0.0)

    def rebalance_due(self, strategy_id: str, book_value: float) -> bool:
        """True when |drift| > max(min_drift_usd, drift_pct_of_book * book)."""
        threshold = max(self.min_drift_usd, self.drift_pct_of_book * book_value)
        return abs(self.drift(strategy_id)) > threshold

    def reset(self, strategy_id: str) -> None:
        """Zero a strategy's drift — call after the rebalance order executes."""
        self._drift.pop(strategy_id, None)


def kelly_size(
    *,
    win_rate: float,
    avg_win: float,
    avg_loss: float,
    kelly_fraction: float,
    capital_allocation: float,
    trades: int,
    min_trades: int = 100,
) -> float | None:
    """Secondary sizing: fractional Kelly (§2 pseudocode).

    UNUSED UNTIL LIVE HISTORY: hard-gated by ``trades >= min_trades``
    (design: ">= 100 trades of live history"). Returns None below the gate —
    callers must fall back to target_size. ``kelly_fraction`` is a
    capital_allocation lookup, not a constant.

    odds = avg_win / avg_loss
    kelly = kelly_fraction * ((odds * win_rate - loss_rate) / odds)
    size  = max(kelly, 0) * capital_allocation   (negative edge → 0)
    """
    if trades < min_trades:
        return None
    if avg_loss <= 0.0:
        raise ValueError(f"avg_loss must be positive, got {avg_loss}")
    odds = avg_win / avg_loss
    loss_rate = 1.0 - win_rate
    kelly = kelly_fraction * ((odds * win_rate - loss_rate) / odds)
    return max(kelly, 0.0) * capital_allocation
