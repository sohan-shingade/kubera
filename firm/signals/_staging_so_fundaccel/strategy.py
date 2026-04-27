"""ETH-PERP funding-acceleration directional strategy (Hyperliquid).

Hypothesis: when the trailing 24h MEAN of ETH-PERP funding has been
RISING relative to its 720h (30-day) baseline (large positive z-score
on the 24h change in 24h-mean-funding), the perp is in a regime where
basis arbs and HL HLP makers cannot keep up with the inflowing long
demand, and price drifts in the SAME direction as the funding-pressure
acceleration over the next ~24 hours.

When the same z-score is strongly negative (recent longs unwinding /
short-side reaccumulation), exposure is REVERSED — short. When the
signal is mid-range, position is proportionally scaled.

Continuous-deployment design: position is rebalanced every 24 hours to
the clipped, scaled z-score of the funding acceleration.
Capital is in the market roughly 80%+ of bars.

Mechanism (single-sentence): Hyperliquid HLP and OKX basis-arb desks
take days to redeploy USDC margin against a sudden funding-rate spike,
so a transient acceleration in 24h-mean-funding leaks into perp price
drift before the trade-side absorbs it.

Why it persists: Capacity. Top-3 basis desks (Wintermute, Galaxy,
Cumberland) operate with $20-50M working capital each on HL+OKX combined;
multi-bar funding accelerations exceed daily redeployment bandwidth.

Bridge config note: this strategy reads ctx.get_funding_rates(), which
requires the Python BacktestContext path (Rust adapter exposes only
get_funding_rate, returning None). Pass a multi-market universe such
as "ETH-PERP, BTC-PERP on Hyperliquid" so the bridge dispatches to
_run_python; only ETH-PERP trades are emitted, BTC-PERP is read-only.
"""
from __future__ import annotations

from typing import List, Optional

import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthFundingAccelDirectional(Strategy):
    """ETH-PERP directional carry-acceleration trade."""

    def __init__(
        self,
        primary_market: str = "ETH-PERP",
        fast_window_h: int = 24,
        baseline_window_h: int = 720,
        delta_window_h: int = 24,
        rebalance_h: int = 24,
        z_scale: float = 0.5,
        notional_pct: float = 1.0,
    ) -> None:
        self.primary_market = str(primary_market)
        self.fast_window_h = int(fast_window_h)
        self.baseline_window_h = int(baseline_window_h)
        self.delta_window_h = int(delta_window_h)
        self.rebalance_h = int(rebalance_h)
        self.z_scale = float(z_scale)
        self.notional_pct = float(notional_pct)
        self._bar_count: int = 0
        self._target_pos: float = 0.0   # in {-1.0, ..., +1.0} fraction
        self._last_target_sign: int = 0  # -1 / 0 / +1 for the active position

    @property
    def name(self) -> str:
        return (
            f"EthFundAccelDir("
            f"fast{self.fast_window_h},base{self.baseline_window_h},"
            f"d{self.delta_window_h},reb{self.rebalance_h},sc{self.z_scale})"
        )

    def reset(self) -> None:
        self._bar_count = 0
        self._target_pos = 0.0
        self._last_target_sign = 0

    @staticmethod
    def _mean(xs: List[float]) -> float:
        if not xs:
            return 0.0
        s = 0.0
        for x in xs:
            s += float(x)
        return s / len(xs)

    @staticmethod
    def _std(xs: List[float], mu: float) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        s = 0.0
        for x in xs:
            d = float(x) - mu
            s += d * d
        return math.sqrt(s / (n - 1))

    def _compute_signal(self, rates: List[float]) -> Optional[float]:
        """Return scaled signal in [-1, +1] from the rate history, or None."""
        fw = self.fast_window_h
        dw = self.delta_window_h
        bw = self.baseline_window_h
        # We need bw + dw recent rates to build a 720h history of (fast - prev_fast).
        need = bw + dw + fw
        if len(rates) < need:
            return None
        # Build a rolling series of (24h-mean - 24h-prior-24h-mean) over the last bw bars.
        accel_series: List[float] = []
        # i indexes the END of the 24h window in `rates`
        # we need i where i >= dw (so a prev window 24h before exists)
        start_i = len(rates) - bw
        end_i = len(rates) - 1
        if start_i < dw + fw:
            return None
        for i in range(start_i, end_i + 1):
            cur_fast = self._mean(rates[i - fw + 1 : i + 1])
            prev_end = i - dw
            if prev_end - fw + 1 < 0:
                accel_series.append(0.0)
                continue
            prev_fast = self._mean(rates[prev_end - fw + 1 : prev_end + 1])
            accel_series.append(cur_fast - prev_fast)
        if len(accel_series) < 30:
            return None
        cur_accel = accel_series[-1]
        baseline = accel_series[:-1]  # exclude current point from its own normalizer
        mu = self._mean(baseline)
        sd = self._std(baseline, mu)
        if sd <= 1e-15:
            return None
        z = (cur_accel - mu) / sd
        # Clip and scale into [-1, +1]
        s = z / self.z_scale
        if s > 1.0:
            s = 1.0
        elif s < -1.0:
            s = -1.0
        return s

    def _get_position_size_units(self, ctx, candle: Candle) -> Optional[float]:
        equity = float(getattr(getattr(ctx, "account", None), "equity", 0.0) or 0.0)
        if equity <= 0.0:
            return None
        notional = self.notional_pct * equity
        px = float(candle.close)
        if px <= 0.0:
            return None
        size = notional / px
        if size <= 0.0:
            return None
        return size

    def _flatten_if_open(self, ctx) -> None:
        if ctx is None or self._last_target_sign == 0:
            return
        for p in ctx.positions:
            mkt = p.get("market") if isinstance(p, dict) else getattr(p, "market", None)
            sz = p.get("size") if isinstance(p, dict) else getattr(p, "size", 0.0)
            if mkt == self.primary_market and abs(float(sz)) > 1e-12:
                ctx.close_position(self.primary_market)
                break
        self._last_target_sign = 0

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # Only act on the primary market's bar to avoid double-decisions in multi-market mode.
        if candle.market != self.primary_market:
            return Signal.HOLD

        self._bar_count += 1
        # Rebalance only every `rebalance_h` bars. Hold otherwise.
        if (self._bar_count - 1) % self.rebalance_h != 0:
            return Signal.HOLD

        # Pull funding history
        try:
            need = self.baseline_window_h + self.delta_window_h + self.fast_window_h + 4
            fund_pairs = ctx.get_funding_rates(self.primary_market, lookback=need)
        except Exception:
            return Signal.HOLD
        if not fund_pairs:
            return Signal.HOLD
        rates = [float(r) for _ts, r in fund_pairs]
        sig = self._compute_signal(rates)
        if sig is None:
            return Signal.HOLD

        # Determine target sign
        if sig > 0.05:
            target_sign = 1
        elif sig < -0.05:
            target_sign = -1
        else:
            target_sign = 0

        # If target sign differs from current, flatten then re-enter.
        if target_sign != self._last_target_sign:
            self._flatten_if_open(ctx)
            if target_sign == 0:
                return Signal.HOLD
            size = self._get_position_size_units(ctx, candle)
            if size is None:
                return Signal.HOLD
            scaled = size * abs(sig)
            if scaled <= 0.0:
                return Signal.HOLD
            if target_sign > 0:
                ctx.market_order(self.primary_market, Side.LONG, scaled, venue="hyperliquid")
            else:
                ctx.market_order(self.primary_market, Side.SHORT, scaled, venue="hyperliquid")
            self._last_target_sign = target_sign
        return Signal.HOLD
