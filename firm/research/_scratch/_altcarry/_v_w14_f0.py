"""Dollar-neutral alt-panel cross-sectional funding carry.

Within a 16-name alt-perp panel, rank names by trailing-mean Hyperliquid funding
rate. Long the lowest-funding names (cheap-to-hold / paid-to-be-long), short the
highest-funding names (crowded levered longs paying peak carry), equal-dollar,
weekly rebalance. Daily/funding series aggregated in-strategy so the construct is
identical under hourly re-runs (rank-hysteresis -> deterministic fills).

DIRECTION flag lets the same code express carry-fade (long low / short high,
the classic crowding-unwind premium) or carry-follow (the momentum-in-funding
variant). Both are tested under the pre-registered sweep.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltFundingCarry(Strategy):
    """Long bottom-K / short top-K alt perps by trailing-mean funding."""

    MARKETS = [
        "ARB-PERP", "AVAX-PERP", "BNB-PERP", "BONK-PERP", "DOGE-PERP",
        "INJ-PERP", "JUP-PERP", "LINK-PERP", "OP-PERP", "PYTH-PERP",
        "RENDER-PERP", "SEI-PERP", "SUI-PERP", "TIA-PERP", "WIF-PERP", "XRP-PERP",
    ]

    MIN_NAMES = 8

    def __init__(
        self,
        fund_window_days: int = 14,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
        follow: int = 0,  # 0 = carry-fade (long low fund), 1 = carry-follow
    ):
        self.fund_window_days = int(fund_window_days)
        self.rebalance_hours = int(rebalance_hours)
        self.n_legs = int(n_legs)
        self.gross_frac = float(gross_frac)
        self.follow = int(follow)
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        d = "Follow" if self.follow else "Fade"
        return (
            f"AltFundingCarry{d}(w{self.fund_window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    def _mean_funding(self, ctx) -> Optional[Dict[str, float]]:
        lookback_hours = self.fund_window_days * 24
        out: Dict[str, float] = {}
        for m in self.MARKETS:
            fr = ctx.get_funding_rates(m, lookback=lookback_hours)
            if not fr or len(fr) < lookback_hours // 2:
                continue
            rates = [float(r[1]) for r in fr]
            if not rates:
                continue
            out[m] = float(np.mean(rates))
        if len(out) < self.MIN_NAMES:
            return None
        return out

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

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

        funds = self._mean_funding(ctx)
        if funds is None:
            return Signal.HOLD

        ranked = sorted(funds, key=funds.get)  # ascending funding
        low = set(ranked[: self.n_legs])       # lowest funding
        high = set(ranked[-self.n_legs :])     # highest funding

        target_side = {}
        if self.follow:
            # carry-follow: long high funding, short low funding
            for m in high:
                target_side[m] = Side.LONG
            for m in low:
                target_side[m] = Side.SHORT
        else:
            # carry-fade: long low funding, short high funding
            for m in low:
                target_side[m] = Side.LONG
            for m in high:
                target_side[m] = Side.SHORT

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
