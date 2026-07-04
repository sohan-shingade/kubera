"""Dollar-neutral alt-panel funding-stability factor.

Within a 9-name alt-perp panel, names whose hourly funding rate has been most
volatile over the trailing window (battleground names: leveraged longs and
squeeze-shorts rotating, funding whipsawing) subsequently underperform names
with stable funding. Long the K most-stable-funding names, short the K most
volatile, equal-dollar, rebalanced every 72h.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingStabilityLS(Strategy):
    """Long bottom-K / short top-K alt perps by trailing funding-rate std."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "WIF-PERP",
        "XRP-PERP",
    ]

    def __init__(
        self,
        vol_window_hours: int = 168,
        n_legs: int = 2,
        rebalance_hours: int = 72,
        gross_frac: float = 0.40,
    ):
        self.vol_window_hours = vol_window_hours
        self.n_legs = n_legs
        self.rebalance_hours = rebalance_hours
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"FundingStabilityLS(w{self.vol_window_hours}h,k{self.n_legs},"
            f"rb{self.rebalance_hours}h,g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _funding_std(self, ctx, market: str) -> Optional[float]:
        """Std of the trailing vol_window_hours hourly funding rates."""
        rates = ctx.get_funding_rates(market, lookback=self.vol_window_hours)
        if not rates or len(rates) < self.vol_window_hours // 2:
            return None
        vals = np.array([r[1] for r in rates], dtype=float)
        return float(np.std(vals))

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
            and ts - self._last_rebalance_ts < self.rebalance_hours * 3600
        ):
            return Signal.HOLD

        scores = []
        for m in self.MARKETS:
            s = self._funding_std(ctx, m)
            if s is None:
                return Signal.HOLD  # warmup: need the full panel
            scores.append(s)
        scores = np.array(scores)

        order = np.argsort(scores)  # ascending: most stable first
        longs = {self.MARKETS[i] for i in order[: self.n_legs]}
        shorts = {self.MARKETS[i] for i in order[-self.n_legs :]}

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        # Close positions that left the book or flipped side; keep the rest.
        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        # Open new legs at equal-dollar notional.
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
