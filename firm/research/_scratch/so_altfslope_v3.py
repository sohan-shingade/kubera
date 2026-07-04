"""Dollar-neutral cross-sectional funding-slope follow on an 8-name alt panel.

Funding slope (24h mean funding minus 168h mean funding, per market) is the
first derivative of leveraged perp positioning. On Hyperliquid alt perps the
retail flow that steepens funding continues for days because the basis desks
that would compress it are capacity-constrained in thin alt books. Long the 2
steepest-rising-funding names, short the 2 steepest-falling, equal-dollar,
rebalanced on a fixed hold clock.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltFundingSlopeFollow(Strategy):
    """Long top-2 / short bottom-2 alt perps by HL funding slope (24h-168h)."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "XRP-PERP",
    ]

    def __init__(
        self,
        short_hours: int = 24,
        long_hours: int = 168,
        hold_hours: int = 24,
        z_window_hours: int = 720,  # 0 = raw slope rank; >0 = z-score by trailing slope std
        n_legs: int = 2,
        gross_frac: float = 0.40,
    ):
        self.short_hours = short_hours
        self.long_hours = long_hours
        self.hold_hours = hold_hours
        self.z_window_hours = z_window_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltFundingSlopeFollow(s{self.short_hours}h,l{self.long_hours}h,"
            f"hold{self.hold_hours}h,z{self.z_window_hours},K{self.n_legs},"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _slope_score(self, ctx, market: str) -> Optional[float]:
        """Funding slope = mean(last short_hours rates) - mean(last long_hours
        rates). If z_window_hours > 0, z-score the current slope against the
        trailing slope distribution computed on the same funding history."""
        need = self.long_hours + (self.z_window_hours if self.z_window_hours else 0)
        rates_ts = ctx.get_funding_rates(market, lookback=need + 8)
        if not rates_ts or len(rates_ts) < need:
            return None
        rates = np.asarray([r for _, r in rates_ts], dtype=float)[-need:]
        if self.z_window_hours == 0:
            return float(rates[-self.short_hours :].mean() - rates[-self.long_hours :].mean())
        # Rolling slope series over the trailing z-window via cumulative sums.
        csum = np.concatenate(([0.0], np.cumsum(rates)))
        n = len(rates)
        ends = np.arange(self.long_hours, n + 1)
        short_means = (csum[ends] - csum[ends - self.short_hours]) / self.short_hours
        long_means = (csum[ends] - csum[ends - self.long_hours]) / self.long_hours
        slopes = short_means - long_means
        cur = slopes[-1]
        hist = slopes[-self.z_window_hours :]
        sd = float(hist.std())
        if sd <= 0:
            return None
        return float((cur - hist.mean()) / sd)

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        if (
            self._last_rebalance_ts is not None
            and ts - self._last_rebalance_ts < self.hold_hours * 3600
        ):
            return Signal.HOLD

        scores = {}
        for m in self.MARKETS:
            s = self._slope_score(ctx, m)
            if s is not None:
                scores[m] = s
        if len(scores) < 2 * self.n_legs + 1:
            return Signal.HOLD

        ranked = sorted(scores, key=scores.get)
        longs = set(ranked[-self.n_legs :])   # steepest-rising funding: follow
        shorts = set(ranked[: self.n_legs])   # steepest-falling: short

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        # Close legs that left the book or flipped; keep matching legs.
        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m, side in target_side.items():
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
