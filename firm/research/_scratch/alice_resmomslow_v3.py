"""Dollar-neutral cross-sectional residual momentum on a 9-name alt panel,
harvested slowly.

Idiosyncratic news in thin alt perp books diffuses slowly through a
retail-dominated holder base, so market-residualized 30d returns (skipping
the most recent 5d) continue over the following weeks. Long the 2 highest
residual-momentum names, short the 2 lowest, equal-dollar. Turnover is kept
low — and net PnL fill-noise-robust — by a weekly-or-slower rebalance clock
plus a rank-hysteresis exit band: a held name is closed only when its rank
leaves a wider band, not when it merely drops out of the entry top/bottom-K.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltResidualMomentumSlow(Strategy):
    """Long top-2 / short bottom-2 alts by 30d-skip-5d residual momentum,
    weekly clock, rank-hysteresis exits."""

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
        formation_days: int = 30,
        skip_days: int = 5,
        beta_window_days: int = 60,
        hold_hours: int = 336,
        n_legs: int = 2,
        exit_band: int = 2,
        min_breadth: int = 6,
        gross_frac: float = 0.40,
    ):
        self.formation_days = formation_days
        self.skip_days = skip_days
        self.beta_window_days = beta_window_days
        self.hold_hours = hold_hours
        self.n_legs = n_legs
        self.exit_band = exit_band
        self.min_breadth = min_breadth
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltResidualMomentumSlow(f{self.formation_days}d,skip{self.skip_days}d,"
            f"b{self.beta_window_days}d,hold{self.hold_hours}h,K{self.n_legs},"
            f"band{self.exit_band},g{self.gross_frac:.2f})"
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

        ranked = sorted(scores, key=scores.get)  # ascending: worst -> best
        n = len(ranked)
        band_longs = set(ranked[-self.exit_band:])    # tolerated zone for longs
        band_shorts = set(ranked[: self.exit_band])   # tolerated zone for shorts
        entry_longs = ranked[-self.n_legs:]
        entry_shorts = ranked[: self.n_legs]

        # Hysteresis: keep a held position while it stays inside its band
        # (and the band hasn't degenerated into overlap on a thin panel).
        held_long: set = set()
        held_short: set = set()
        for pos in list(ctx.positions):
            m = pos.market
            keep = False
            if m in scores:
                if pos.side == Side.LONG and m in band_longs and m not in band_shorts:
                    keep = True
                elif pos.side == Side.SHORT and m in band_shorts and m not in band_longs:
                    keep = True
            if keep:
                if pos.side == Side.LONG:
                    held_long.add(m)
                else:
                    held_short.add(m)
            else:
                ctx.close_position(m)

        # Fill vacancies from the entry extremes, best-ranked first.
        add_long = [
            m for m in reversed(entry_longs)
            if m not in held_long and m not in held_short
        ][: max(0, self.n_legs - len(held_long))]
        add_short = [
            m for m in entry_shorts
            if m not in held_short and m not in held_long
        ][: max(0, self.n_legs - len(held_short))]

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m, side in [(m, Side.LONG) for m in add_long] + [
            (m, Side.SHORT) for m in add_short
        ]:
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
