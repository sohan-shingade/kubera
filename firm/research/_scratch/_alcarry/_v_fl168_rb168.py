"""Dollar-neutral cross-sectional funding carry on a 12-name perp panel.

Rank the panel by trailing-mean hourly funding rate. Long the K lowest-funding
names (crowded shorts / discount), short the K highest-funding names (crowded
leverage-financed longs / premium), equal-dollar, rebalanced on a fixed clock
with rank hysteresis (only flip a name when its target side changes). Funding is
the periodic payment that tethers perp to spot; the cross-sectional spread in
funding is a capacity-constrained carry premium that basis desks cannot fully
arb away (borrowable-spot float + exchange position limits bind). Funding is read
from ctx as it streams, so no look-ahead; ranks move slowly so re-runs are
bit-identical.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingCarryXSect(Strategy):
    """Long bottom-K / short top-K perps by trailing-mean funding rate."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "BTC-PERP",
        "DOGE-PERP",
        "ETH-PERP",
        "LINK-PERP",
        "SOL-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "WIF-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        funding_lookback: int = 168,   # hours of trailing funding averaged for the rank
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.funding_lookback = funding_lookback
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"FundingCarryXSect(fl{self.funding_lookback}h,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _panel_funding(self, ctx) -> Optional[Dict[str, float]]:
        """Trailing-mean hourly funding rate per available name. None if breadth
        below MIN_NAMES. A name needs at least half the lookback window of
        funding observations to be ranked (avoids ranking on one stale print)."""
        min_obs = max(4, self.funding_lookback // 2)
        scores: Dict[str, float] = {}
        for m in self.MARKETS:
            rates = ctx.get_funding_rates(m, lookback=self.funding_lookback)
            if not rates or len(rates) < min_obs:
                continue
            vals = [r[1] for r in rates]
            scores[m] = float(np.mean(vals))
        if len(scores) < self.MIN_NAMES:
            return None
        return scores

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

        scores = self._panel_funding(ctx)
        if scores is None:
            return Signal.HOLD

        ranked = sorted(scores, key=scores.get)   # ascending funding
        longs = set(ranked[: self.n_legs])         # lowest funding -> long
        shorts = set(ranked[-self.n_legs :])       # highest funding -> short

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        # Hysteresis: close positions that left the book or flipped side; keep the rest.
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
