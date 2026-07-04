"""Dollar-neutral cross-sectional residual momentum on a 9-name alt panel.

Idiosyncratic news in thin alt perp books diffuses slowly through a
retail-dominated holder base, so market-residualized 30-60d returns continue
over the following week. Skipping the most recent 5 days side-steps the
short-horizon idio reversal. Long the 2 highest residual-momentum names,
short the 2 lowest, equal-dollar, rebalanced on a fixed hold clock.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltResidualMomentum(Strategy):
    """Long top-2 / short bottom-2 alt perps by 30d-skip-5d residual momentum."""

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
        formation_days: int = 60,
        skip_days: int = 5,
        beta_window_days: int = 60,
        hold_hours: int = 168,
        n_legs: int = 2,
        min_breadth: int = 6,
        gross_frac: float = 0.40,
    ):
        self.formation_days = formation_days
        self.skip_days = skip_days
        self.beta_window_days = beta_window_days
        self.hold_hours = hold_hours
        self.n_legs = n_legs
        self.min_breadth = min_breadth
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltResidualMomentum(f{self.formation_days}d,skip{self.skip_days}d,"
            f"b{self.beta_window_days}d,hold{self.hold_hours}h,K{self.n_legs},"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> dict:
        out: dict = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _scores(self, ctx, current_day: int) -> Optional[dict]:
        """Residual momentum score per market on the common daily grid.

        Beta is estimated on the beta_window days ENDING before the formation
        window's skip cut, then residuals are cumulated over
        [t - formation_days, t - skip_days)."""
        need_days = self.beta_window_days + self.formation_days + 1
        lookback_hours = (need_days + 10) * 24
        per_market = {}
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if len(dc) >= need_days:
                per_market[m] = dc
        if len(per_market) < self.min_breadth:
            return None
        names = sorted(per_market)
        common = set(per_market[names[0]].keys())
        for m in names[1:]:
            common &= set(per_market[m].keys())
        common.discard(current_day)
        days = sorted(common)
        if len(days) < need_days:
            return None
        days = days[-need_days:]
        closes = np.array(
            [[per_market[m][d] for m in names] for d in days], dtype=float
        )
        if not np.all(closes > 0):
            return None
        rets = np.diff(np.log(closes), axis=0)  # (need_days-1) x n
        idx = rets.mean(axis=1)

        n_form = self.formation_days
        est = rets[:-n_form]
        est_idx = idx[:-n_form]
        var = est_idx.var()
        if var <= 0:
            return None
        betas = ((est - est.mean(axis=0)) * (est_idx - est_idx.mean())[:, None]).mean(
            axis=0
        ) / var

        form = rets[-n_form : -self.skip_days]
        form_idx = idx[-n_form : -self.skip_days]
        resid = form - form_idx[:, None] * betas[None, :]
        sums = resid.sum(axis=0)
        return {m: float(s) for m, s in zip(names, sums)}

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

        scores = self._scores(ctx, current_day=ts // 86400)
        if scores is None or len(scores) < 2 * self.n_legs + 1:
            return Signal.HOLD

        ranked = sorted(scores, key=scores.get)
        longs = set(ranked[-self.n_legs :])
        shorts = set(ranked[: self.n_legs])

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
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
