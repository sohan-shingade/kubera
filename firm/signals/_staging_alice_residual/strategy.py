"""BtcFundingSqueezeLong - LONG BTC-PERP when 24h-smoothed HL funding z << 0.

Hypothesis: When BTC-PERP's 24h-smoothed Hyperliquid funding rate falls more
than ~2 sigma below its trailing 336h (14-day) mean, the short side of the
perp book has become overcrowded - shorts are paying longs at a rate
materially below the trailing 2-week carry. Over the next 24-48 hours, that
overcrowding tends to release as funding mean-reverts and price ticks up
(short-squeeze + market-maker rebalancing).

The signal is LONG-ONLY. The symmetric short leg (positive funding extreme)
is regime-unstable - in 2024's BTC bull-run, even very crowded longs kept
working; in 2025's chop they didn't. The long leg works in both regimes
because the asymmetry comes from a real mechanism (negative funding implies
shorts who are paying carry every hour, raising their breakeven through
the holding window) that does not depend on overall market direction.

Mechanism (named frictions, named participants):
  * On Hyperliquid, perp shorts pay funding to longs when the rate is negative.
    Smaller delta-one short books (retail and mid-tier prop shorts that have
    not hedged via spot) face climbing breakeven through the holding period.
  * Cross-venue basis-arb desks (Wintermute London, Cumberland Chicago, GSR HK)
    that run HL-vs-spot books recognize when HL funding deviates >=2 sigma from
    its trailing 14-day mean and lean long via Hyperliquid market-orders to
    arbitrage the dislocation.
  * Their books are inventory-constrained at low-tens-of-millions per side at
    HL book depth, so the squeeze plays out gradually over 12-48 hours rather
    than within one bar - leaving a tradeable forward return.
  * The 2-sigma+ filter is mechanistic - smaller deviations are normal funding
    curve rebalancing without real positioning imbalance.

Mechanics (hourly bars):
  * Smooth funding by 24h trailing mean.
  * Compute rolling z-score of the smoothed series over a 336h (14-day) window.
  * If flat AND z <= entry_z (default -2.0): open LONG sized at
    position_size_pct of equity.
  * Hold for at most hold_h hours. Close on time exit.

Single execution venue: Hyperliquid. Single market: BTC-PERP. Funding from HL.
"""

from __future__ import annotations

import math
from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


class BtcFundingSqueezeLong(Strategy):
    """LONG BTC-PERP when 24h-smoothed HL funding z-score <= entry_z (negative)."""

    def __init__(
        self,
        zscore_window: int = 336,
        smoothing_h: int = 24,
        entry_z: float = -2.0,
        hold_h: int = 48,
        position_size_pct: float = 0.9,
    ) -> None:
        self.zscore_window = int(zscore_window)
        self.smoothing_h = int(smoothing_h)
        self.entry_z = float(entry_z)
        self.hold_h = int(hold_h)
        self.position_size_pct = float(position_size_pct)
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcFundingSqueezeLong("
            f"w={self.zscore_window}h,smooth={self.smoothing_h}h,"
            f"z_in={self.entry_z},hold={self.hold_h}h)"
        )

    def reset(self) -> None:
        self._entry_ts = None

    @staticmethod
    def _mean(xs: List[float]) -> float:
        n = len(xs)
        if n == 0:
            return 0.0
        s = 0.0
        for x in xs:
            s += x
        return s / n

    @staticmethod
    def _std(xs: List[float], mean: float) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        s = 0.0
        for x in xs:
            d = x - mean
            s += d * d
        return math.sqrt(s / (n - 1))

    def _compute_z(self, fund_rates: List[float]) -> Optional[float]:
        smooth = self.smoothing_h
        win = self.zscore_window
        n = len(fund_rates)
        if n < win + smooth:
            return None
        smoothed: List[float] = []
        for i in range(smooth, smooth + win):
            avg = self._mean(fund_rates[i - smooth : i])
            smoothed.append(avg)
        current = self._mean(fund_rates[-smooth:])
        m = self._mean(smoothed)
        sd = self._std(smoothed, m)
        if sd <= 1e-15:
            return None
        return (current - m) / sd

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        ts = int(candle.ts)
        market = candle.market

        if self._entry_ts is not None:
            held_h = (ts - self._entry_ts) // 3600
            if held_h >= self.hold_h:
                ctx.close_position(market)
                self._entry_ts = None
            return Signal.HOLD

        need = self.zscore_window + self.smoothing_h
        try:
            fund_pairs = ctx.get_funding_rates(market, lookback=need)
        except Exception:
            return Signal.HOLD
        if fund_pairs is None or len(fund_pairs) < need:
            return Signal.HOLD

        rates = [float(r) for (_t, r) in fund_pairs[-need:]]
        z = self._compute_z(rates)
        if z is None:
            return Signal.HOLD

        if z > self.entry_z:
            return Signal.HOLD

        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 1000.0
        cur_close = float(candle.close)
        if cur_close <= 0.0:
            return Signal.HOLD
        size = (equity * self.position_size_pct) / cur_close
        if size <= 0:
            return Signal.HOLD

        ctx.market_order(market, Side.LONG, size)
        self._entry_ts = ts
        return Signal.HOLD
