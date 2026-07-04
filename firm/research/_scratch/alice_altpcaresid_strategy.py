"""Dollar-neutral alt-panel PCA-residual reversion.

Within an 8-name alt-perp panel, the component of a name's 5-day return not
explained by the panel's top-2 principal components mean-reverts over the
following days. Long the 2 most-negative residuals, short the 2 most-positive,
equal-dollar, rebalanced every 96h. Daily returns are aggregated in-strategy
from the hourly feed so the construct is identical under hourly re-runs.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltPcaResidualReversion(Strategy):
    """Long bottom-2 / short top-2 alt perps by PCA-residual of 5d returns."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "SEI-PERP",
    ]

    def __init__(
        self,
        pca_window_days: int = 60,
        n_factors: int = 2,
        score_days: int = 5,
        rebalance_hours: int = 96,
        n_legs: int = 2,
        gross_frac: float = 0.40,
    ):
        self.pca_window_days = pca_window_days
        self.n_factors = n_factors
        self.score_days = score_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltPcaResidualReversion(pca{self.pca_window_days}d,"
            f"f{self.n_factors},s{self.score_days}d,rb{self.rebalance_hours}h,"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> dict:
        """Map UTC day index -> last close of that day."""
        out: dict = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _panel_returns(self, ctx, current_day: int) -> Optional[np.ndarray]:
        """((pca_window_days + score_days) x n_markets) matrix of trailing
        daily returns, ending at the last fully completed UTC day. None if
        insufficient data."""
        need_days = self.pca_window_days + self.score_days + 1
        lookback_hours = (need_days + 10) * 24
        per_market = []
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                return None
            per_market.append(self._daily_closes(candles))
        # Days fully present across the whole panel, excluding the current
        # (incomplete) day.
        common = set(per_market[0].keys())
        for d in per_market[1:]:
            common &= set(d.keys())
        common.discard(current_day)
        days = sorted(common)
        if len(days) < need_days:
            return None
        days = days[-need_days:]
        closes = np.array(
            [[dc[d] for dc in per_market] for d in days], dtype=float
        )
        if not np.all(closes > 0):
            return None
        return np.diff(np.log(closes), axis=0)

    def _residual_scores(self, rets: np.ndarray) -> np.ndarray:
        """Fit top-k PCs on the trailing estimation window (the rows BEFORE
        the score period, so the recent dislocation cannot load into the
        factors), then residualize the last score_days returns against those
        factor directions and sum per market."""
        est = rets[: -self.score_days]
        mean = est.mean(axis=0, keepdims=True)
        X = est - mean
        _, _, Vt = np.linalg.svd(X, full_matrices=False)
        Vk = Vt[: self.n_factors]
        recent = rets[-self.score_days :] - mean
        resid = recent - (recent @ Vk.T) @ Vk
        return resid.sum(axis=0)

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

        rets = self._panel_returns(ctx, current_day=ts // 86400)
        if rets is None:
            return Signal.HOLD

        scores = self._residual_scores(rets)
        order = np.argsort(scores)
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
