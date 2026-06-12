"""E9 — position sizing + executable rounding (KUBERA_V2_DESIGN.md §2 Position Sizing).

Tests-first (CLAUDE.md bug loop). Invariants under test:

  - target_size: vol targeting (target_vol / realized_vol * allocation);
    realized_vol → 0 caps leverage at max_leverage (default 3x of allocation).
  - round_to_executable: emitted sizes always on the venue size_step grid
    (floor toward zero); never emits an order with notional in (0, $10);
    returns venue units, sign preserved.
  - DriftAccumulator: skipped/unrounded delta conserves value exactly
    (accumulated drift == sum of recorded deltas); rebalance_due fires when
    |drift| > max($10, 0.5% of book); resets on execution.
  - kelly_size: fractional Kelly per design pseudocode, gated by >= 100
    live trades (returns None below the gate — unused until live history).

hypothesis is not installed in this environment, so property tests are
parametrized loops over randomized cases with a fixed seed.

Pure math module — no DB, no firm/ paths touched.
"""
from __future__ import annotations

import math
import random

import pytest

from risk.sizing import (
    DriftAccumulator,
    kelly_size,
    round_to_executable,
    target_size,
)


# ---------------------------------------------------------------------------
# target_size — volatility targeting
# ---------------------------------------------------------------------------

class TestTargetSize:
    def test_basic_vol_targeting(self):
        # raw_size = target_vol / realized_vol * capital_allocation
        assert target_size(0.20, 0.40, 1000.0) == pytest.approx(500.0)

    def test_scales_up_when_realized_below_target(self):
        assert target_size(0.30, 0.15, 1000.0) == pytest.approx(2000.0)

    def test_zero_realized_vol_caps_at_default_3x(self):
        # Guard: realized_vol → 0 must not emit infinite size.
        assert target_size(0.20, 0.0, 1000.0) == pytest.approx(3000.0)

    def test_tiny_realized_vol_caps_at_default_3x(self):
        assert target_size(0.20, 1e-12, 1000.0) == pytest.approx(3000.0)

    def test_negative_realized_vol_treated_as_zero(self):
        assert target_size(0.20, -0.1, 1000.0) == pytest.approx(3000.0)

    def test_max_leverage_param_respected(self):
        assert target_size(0.20, 0.0, 1000.0, max_leverage=5.0) == pytest.approx(5000.0)
        # Cap also binds when the ratio merely exceeds it.
        assert target_size(0.40, 0.05, 1000.0, max_leverage=2.0) == pytest.approx(2000.0)

    def test_under_cap_ratio_unaffected_by_cap(self):
        assert target_size(0.10, 0.20, 1000.0, max_leverage=5.0) == pytest.approx(500.0)


# ---------------------------------------------------------------------------
# round_to_executable — venue size_step grid + min notional floor
# ---------------------------------------------------------------------------

class TestRoundToExecutable:
    def test_floors_to_size_step_grid(self):
        # $1234.56 at price $97.30, step 0.01 → 12.68... units → 12.68
        size = round_to_executable(1234.56, 97.30, 0.01)
        assert size == pytest.approx(12.68)

    def test_exact_grid_value_unchanged(self):
        size = round_to_executable(1000.0, 100.0, 0.001)
        assert size == pytest.approx(10.0)

    def test_below_min_notional_skips_to_zero(self):
        assert round_to_executable(9.99, 1.0, 0.001) == 0.0

    def test_rounding_can_push_below_min_notional(self):
        # $13 raw at price $1, step 9.0 → floors to 9 units = $9 < $10 → skip
        assert round_to_executable(13.0, 1.0, 9.0) == 0.0
        # $17.99 raw → still floors to 9 units = $9 < $10 → skip
        assert round_to_executable(17.99, 1.0, 9.0) == 0.0
        # $18 raw → 2 steps = 18 units = $18 ≥ $10 → emitted
        assert round_to_executable(18.0, 1.0, 9.0) == pytest.approx(18.0)

    def test_exactly_min_notional_is_emitted(self):
        # delta notional < min skips; == min is executable
        assert round_to_executable(10.0, 1.0, 0.001) == pytest.approx(10.0)

    def test_sign_preserved_for_sells(self):
        size = round_to_executable(-1234.56, 97.30, 0.01)
        assert size == pytest.approx(-12.68)

    def test_negative_below_min_notional_skips(self):
        assert round_to_executable(-5.0, 1.0, 0.001) == 0.0

    def test_custom_min_order_notional(self):
        assert round_to_executable(50.0, 1.0, 0.001, min_order_notional=100.0) == 0.0
        assert round_to_executable(150.0, 1.0, 0.001, min_order_notional=100.0) == pytest.approx(150.0)

    def test_zero_raw_size_is_zero(self):
        assert round_to_executable(0.0, 100.0, 0.01) == 0.0

    @pytest.mark.parametrize("price,size_step", [(0.0, 0.01), (-1.0, 0.01), (100.0, 0.0), (100.0, -0.1)])
    def test_invalid_price_or_step_raises(self, price, size_step):
        with pytest.raises(ValueError):
            round_to_executable(100.0, price, size_step)


# ---------------------------------------------------------------------------
# Property tests (seeded randomized cases — hypothesis not installed)
# ---------------------------------------------------------------------------

_STEPS = [1e-5, 1e-4, 1e-3, 1e-2, 0.1, 1.0, 5.0]


def _random_cases(n: int = 500, seed: int = 1337):
    rng = random.Random(seed)
    for _ in range(n):
        raw = rng.uniform(-50_000.0, 50_000.0)
        price = rng.uniform(0.01, 120_000.0)
        step = rng.choice(_STEPS)
        yield raw, price, step


class TestRoundingProperties:
    def test_emitted_sizes_always_on_size_step_grid(self):
        for raw, price, step in _random_cases():
            size = round_to_executable(raw, price, step)
            n_steps = size / step
            assert abs(n_steps - round(n_steps)) < 1e-6, (
                f"off-grid size {size} for raw={raw} price={price} step={step}"
            )

    def test_never_emits_notional_in_open_interval_zero_to_min(self):
        for raw, price, step in _random_cases(seed=4242):
            size = round_to_executable(raw, price, step)
            notional = abs(size) * price
            assert notional == 0.0 or notional >= 10.0 - 1e-9, (
                f"sub-$10 order: notional={notional} raw={raw} price={price} step={step}"
            )

    def test_never_rounds_magnitude_up(self):
        for raw, price, step in _random_cases(seed=99):
            size = round_to_executable(raw, price, step)
            assert abs(size) * price <= abs(raw) + 1e-6
            assert size == 0.0 or math.copysign(1.0, size) == math.copysign(1.0, raw)


class TestDriftAccumulator:
    def test_drift_starts_at_zero(self):
        acc = DriftAccumulator()
        assert acc.drift("strat_a") == 0.0

    def test_conserves_value_exactly(self):
        # skipped delta == accumulated drift EXACTLY (same float ops, same order)
        acc = DriftAccumulator()
        rng = random.Random(7)
        expected = 0.0
        for _ in range(300):
            raw = rng.uniform(-5_000.0, 5_000.0)
            price = rng.uniform(0.5, 50_000.0)
            step = rng.choice(_STEPS)
            size = round_to_executable(raw, price, step)
            executed_notional = size * price
            acc.record("strat_a", raw, executed_notional)
            expected = expected + (raw - executed_notional)
        assert acc.drift("strat_a") == expected

    def test_per_strategy_isolation(self):
        acc = DriftAccumulator()
        acc.record("a", 9.0, 0.0)
        acc.record("b", -4.0, 0.0)
        assert acc.drift("a") == pytest.approx(9.0)
        assert acc.drift("b") == pytest.approx(-4.0)

    def test_rebalance_due_dollar_floor_dominates_small_book(self):
        # book $1,000 → 0.5% = $5 → threshold = max($10, $5) = $10
        acc = DriftAccumulator()
        acc.record("s", 9.0, 0.0)
        assert not acc.rebalance_due("s", 1000.0)
        acc.record("s", 2.0, 0.0)  # drift now $11 > $10
        assert acc.rebalance_due("s", 1000.0)

    def test_rebalance_due_pct_dominates_large_book(self):
        # book $10,000 → 0.5% = $50 → threshold $50
        acc = DriftAccumulator()
        acc.record("s", 30.0, 0.0)
        assert not acc.rebalance_due("s", 10_000.0)
        acc.record("s", 21.0, 0.0)  # drift $51 > $50
        assert acc.rebalance_due("s", 10_000.0)

    def test_rebalance_due_uses_absolute_drift(self):
        acc = DriftAccumulator()
        acc.record("s", -11.0, 0.0)
        assert acc.rebalance_due("s", 1000.0)

    def test_threshold_is_strict_inequality(self):
        acc = DriftAccumulator()
        acc.record("s", 10.0, 0.0)  # |drift| == $10, not > $10
        assert not acc.rebalance_due("s", 1000.0)

    def test_reset_on_execution(self):
        acc = DriftAccumulator()
        acc.record("s", 25.0, 0.0)
        assert acc.rebalance_due("s", 1000.0)
        acc.reset("s")
        assert acc.drift("s") == 0.0
        assert not acc.rebalance_due("s", 1000.0)

    def test_unknown_strategy_never_due(self):
        acc = DriftAccumulator()
        assert not acc.rebalance_due("ghost", 1_000_000.0)


class TestVolTargetingEndToEnd:
    def test_vol_target_hit_within_rounding_error_on_large_book(self):
        # Large book: rounding to the grid must leave realized exposure vol
        # within one grid-cell notional of the target.
        rng = random.Random(2026)
        for _ in range(100):
            alloc = rng.uniform(100_000.0, 5_000_000.0)
            target_vol = rng.uniform(0.05, 0.40)
            realized_vol = rng.uniform(0.10, 1.50)
            price = rng.uniform(1.0, 100_000.0)
            step = rng.choice(_STEPS)
            raw = target_size(target_vol, realized_vol, alloc)
            size = round_to_executable(raw, price, step)
            achieved_vol = (size * price / alloc) * realized_vol
            intended_vol = (raw / alloc) * realized_vol
            grid_cell_vol = (step * price / alloc) * realized_vol
            assert abs(achieved_vol - intended_vol) <= grid_cell_vol + 1e-9


# ---------------------------------------------------------------------------
# kelly_size — secondary path, gated by live-trade count
# ---------------------------------------------------------------------------

class TestKellySize:
    def test_gated_below_min_trades_returns_none(self):
        assert kelly_size(
            win_rate=0.55, avg_win=150.0, avg_loss=100.0,
            kelly_fraction=0.5, capital_allocation=1000.0, trades=99,
        ) is None

    def test_formula_at_gate(self):
        # odds = 150/100 = 1.5; kelly = (1.5*0.55 - 0.45)/1.5 = 0.25
        # fractional: 0.5 * 0.25 = 0.125 → size = $125 on $1,000
        size = kelly_size(
            win_rate=0.55, avg_win=150.0, avg_loss=100.0,
            kelly_fraction=0.5, capital_allocation=1000.0, trades=100,
        )
        assert size == pytest.approx(125.0)

    def test_negative_edge_clamps_to_zero(self):
        # odds=1.0, kelly = (0.4 - 0.6)/1.0 = -0.2 → no edge → size 0
        size = kelly_size(
            win_rate=0.40, avg_win=100.0, avg_loss=100.0,
            kelly_fraction=0.5, capital_allocation=1000.0, trades=200,
        )
        assert size == 0.0

    def test_min_trades_param(self):
        kwargs = dict(
            win_rate=0.55, avg_win=150.0, avg_loss=100.0,
            kelly_fraction=0.5, capital_allocation=1000.0,
        )
        assert kelly_size(trades=49, min_trades=50, **kwargs) is None
        assert kelly_size(trades=50, min_trades=50, **kwargs) is not None

    def test_invalid_avg_loss_raises(self):
        with pytest.raises(ValueError):
            kelly_size(
                win_rate=0.55, avg_win=150.0, avg_loss=0.0,
                kelly_fraction=0.5, capital_allocation=1000.0, trades=200,
            )
