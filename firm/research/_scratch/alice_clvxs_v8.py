"""Dollar-neutral alt-panel cross-sectional intrabar flow asymmetry (CLV rank).

Close Location Value per hourly bar, clv = (2c - h - l)/(h - l), measures
where within the bar's range the close printed. Names that persistently close
near bar highs are absorbing offers (patient accumulation through thin alt
books); ranked cross-sectionally and traded dollar-neutral this isolates
relative flow pressure from shared beta. Long top-K mean-CLV names, short
bottom-K (follow=True), with a rank-hysteresis exit band for determinism and
turnover control.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltClvFlowRank(Strategy):
    """Long top-K / short bottom-K alt perps by trailing mean close-location."""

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
        clv_window_hours: int = 480,
        follow: bool = False,
        rebalance_hours: int = 144,
        n_legs: int = 2,
        exit_band: int = 2,
        gross_frac: float = 0.40,
    ):
        self.clv_window_hours = clv_window_hours
        self.follow = follow
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.exit_band = exit_band
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        d = "follow" if self.follow else "fade"
        return (
            f"AltClvFlowRank(W{self.clv_window_hours}h,{d},"
            f"rb{self.rebalance_hours}h,K{self.n_legs},"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _mean_clv(self, candles: List[Candle], now_ts: int) -> Optional[float]:
        """Mean close-location value over the trailing window, using only
        bars strictly before the current bar so primary and non-primary
        markets see the same cutoff."""
        closed = [c for c in candles if c.ts < now_ts]
        if len(closed) < self.clv_window_hours:
            return None
        vals = []
        for c in closed[-self.clv_window_hours :]:
            rng = c.high - c.low
            if rng <= 0:
                vals.append(0.0)
            else:
                vals.append((2.0 * c.close - c.high - c.low) / rng)
        return float(np.mean(vals))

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
            candles = ctx.get_candles(m, lookback=self.clv_window_hours + 8)
            if not candles:
                return Signal.HOLD
            s = self._mean_clv(candles, ts)
            if s is None:
                return Signal.HOLD
            scores[m] = s

        # Rank ascending by score; ties broken by MARKETS order (stable sort).
        ranked = sorted(self.MARKETS, key=lambda m: scores[m])
        if self.follow:
            short_pool = ranked[: self.n_legs + self.exit_band]
            long_pool = ranked[-(self.n_legs + self.exit_band) :]
            long_core = ranked[-self.n_legs :]
            short_core = ranked[: self.n_legs]
        else:
            long_pool = ranked[: self.n_legs + self.exit_band]
            short_pool = ranked[-(self.n_legs + self.exit_band) :]
            long_core = ranked[: self.n_legs]
            short_core = ranked[-self.n_legs :]

        # Hysteresis: keep held legs while they remain inside the wider band.
        held_long, held_short = set(), set()
        for pos in list(ctx.positions):
            m = pos.market
            if pos.side == Side.LONG and m in long_pool:
                held_long.add(m)
            elif pos.side == Side.SHORT and m in short_pool:
                held_short.add(m)
            else:
                ctx.close_position(m)

        # Top up to n_legs per side from the core ranking outward.
        want_long = list(held_long)
        for m in reversed(long_core) if self.follow else long_core:
            if len(want_long) >= self.n_legs:
                break
            if m not in held_long and m not in held_short:
                want_long.append(m)
        want_short = list(held_short)
        for m in short_core:
            if len(want_short) >= self.n_legs:
                break
            if m not in held_short and m not in held_long and m not in want_long:
                want_short.append(m)

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m in want_long:
            if m in held_long:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, Side.LONG, leg_notional / price)
        for m in want_short:
            if m in held_short:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, Side.SHORT, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
