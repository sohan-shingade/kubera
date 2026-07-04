"""Dollar-neutral alt-panel cross-sectional semivariance-share rank.

RSV share over trailing W hours of hourly log returns,
share = sum(r^2 | r>0) / sum(r^2), separates how variance arrives from how
large it is. Names whose variance is upside-dominant carry the footprint of
aggressive burst buying in thin alt books; ranked cross-sectionally and
traded dollar-neutral (long top-K / short bottom-K when follow=True) this
bets on relative variance asymmetry with shared beta stripped out. Full
re-rank every rebalance (no hysteresis) keeps trade density honest.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltRsvShareRank(Strategy):
    """Long top-K / short bottom-K alt perps by upside-semivariance share."""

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
        rsv_window_hours: int = 168,
        follow: bool = False,
        rebalance_hours: int = 96,
        n_legs: int = 2,
        gross_frac: float = 0.40,
    ):
        self.rsv_window_hours = rsv_window_hours
        self.follow = follow
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        d = "follow" if self.follow else "fade"
        return (
            f"AltRsvShareRank(W{self.rsv_window_hours}h,{d},"
            f"rb{self.rebalance_hours}h,K{self.n_legs},"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _rsv_share(self, candles: List[Candle], now_ts: int) -> Optional[float]:
        """Upside share of realized semivariance over the trailing window,
        using only bars strictly before the current bar so primary and
        non-primary markets see the same cutoff."""
        closed = [c for c in candles if c.ts < now_ts]
        if len(closed) < self.rsv_window_hours + 1:
            return None
        closes = np.array(
            [c.close for c in closed[-(self.rsv_window_hours + 1) :]], dtype=float
        )
        if not np.all(closes > 0):
            return None
        rets = np.diff(np.log(closes))
        total = float(np.sum(rets * rets))
        if total <= 0:
            return None
        up = float(np.sum(rets[rets > 0] ** 2))
        return up / total

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=2)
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

        scores = {}
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=self.rsv_window_hours + 10)
            if not candles:
                return Signal.HOLD
            s = self._rsv_share(candles, ts)
            if s is None:
                return Signal.HOLD
            scores[m] = s

        # Rank ascending; ties broken by MARKETS order (stable sort).
        ranked = sorted(self.MARKETS, key=lambda m: scores[m])
        if self.follow:
            longs = set(ranked[-self.n_legs :])
            shorts = set(ranked[: self.n_legs])
        else:
            longs = set(ranked[: self.n_legs])
            shorts = set(ranked[-self.n_legs :])

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        # Close positions that left the book or flipped side; keep the rest.
        held = set()
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held.add(m)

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
