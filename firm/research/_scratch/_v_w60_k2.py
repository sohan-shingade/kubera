"""Dollar-neutral alt-panel betting-against-downside-risk.

Within an 11-name alt-perp panel, rank names by trailing DOWNSIDE realized
semivariance of daily returns (mean of squared negative daily log-returns over a
rolling window). Long the lowest-downside-semivariance names, short the highest,
equal-dollar, rebalanced weekly. Leverage-seeking perp longs crowd the violently
moving (high downside-semivariance) names, so those names are structurally
over-owned and over-priced vs the calm low-downside-risk names, which earn the
defensive premium. Daily returns are aggregated in-strategy from the hourly feed
so the construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBetAgainstDownsideRisk(Strategy):
    """Long bottom-K / short top-K alt perps by trailing downside semivariance."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        semivar_window_days: int = 60,
        rebalance_hours: int = 168,
        n_legs: int = 2,
        gross_frac: float = 0.40,
    ):
        self.semivar_window_days = semivar_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltBetAgainstDownsideRisk(w{self.semivar_window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        """Map UTC day index -> last close of that day."""
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _panel_downside_semivar(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Downside realized semivariance of each available name's daily returns
        over the trailing window: mean(min(r,0)^2). Uses a fixed calendar-day grid
        ending at the last fully completed UTC day; names missing any day on the
        grid are skipped. None if breadth < MIN_NAMES."""
        need_days = self.semivar_window_days + 1  # closes -> window returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        names: List[str] = []
        dsv: List[float] = []
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if any(d not in dc for d in grid):
                continue
            row = [dc[d] for d in grid]
            if any(p <= 0 for p in row):
                continue
            rets = np.diff(np.log(np.array(row, dtype=float)))
            neg = np.minimum(rets, 0.0)
            names.append(m)
            dsv.append(float(np.mean(neg * neg)))

        if len(names) < self.MIN_NAMES:
            return None
        return dict(zip(names, dsv))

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

        scores = self._panel_downside_semivar(ctx, current_day=ts // 86400)
        if scores is None:
            return Signal.HOLD

        ranked = sorted(scores, key=scores.get)  # ascending downside semivar
        longs = set(ranked[: self.n_legs])        # calmest -> long
        shorts = set(ranked[-self.n_legs :])      # crashiest -> short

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
