"""SUI idiosyncratic-residual timing vs an equal-weight liquid-alt basket.

SUI-PERP is a thin Move-L1 perp. We hedge SUI's rolling beta to an equal-weight
basket of six liquid clean-pyth alts (ARB/AVAX/BNB/DOGE/LINK/XRP), isolate SUI's
idiosyncratic daily return (residual), and take a directional SUI position on the
sign of its trailing cumulative residual z-score. The residual continues
(thematic single-name parent-order flow that HL market-makers cannot distinguish
from noise inside the execution window) rather than reverts — direction is a
fixed parameter, set by in-sample screening.

Daily bars are aggregated in-strategy from the hourly feed so the construct is
identical when the reviewer re-runs at the default hourly resolution. BTC/ETH/SOL
are deliberately excluded from the basket: their candle rows carry a 4-venue
duplicate that poisons a price stream; every market used here is single-venue
pyth. A defensive venue=='pyth' filter is applied regardless.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SuiResidualTiming(Strategy):
    """Directional SUI timed by its idiosyncratic residual vs an alt basket."""

    PRIMARY = "SUI-PERP"
    BASKET = ["ARB-PERP", "AVAX-PERP", "BNB-PERP", "DOGE-PERP", "LINK-PERP", "XRP-PERP"]
    MIN_BASKET = 4  # need this many basket names present on the grid to trade

    def __init__(
        self,
        beta_window_days: int = 60,
        horizon_days: int = 7,
        z_threshold: float = 1.0,
        continuation: bool = False,
        gross_frac: float = 0.50,
    ):
        self.beta_window_days = beta_window_days
        self.horizon_days = horizon_days
        self.z_threshold = z_threshold
        self.continuation = continuation
        self.gross_frac = gross_frac
        self._last_day: Optional[int] = None

    @property
    def name(self) -> str:
        mode = "cont" if self.continuation else "rev"
        return (
            f"SuiResidualTiming(W{self.beta_window_days}d,H{self.horizon_days}d,"
            f"z{self.z_threshold:.1f},{mode})"
        )

    def reset(self) -> None:
        self._last_day = None

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        """UTC-day index -> last pyth close of that day."""
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 86400] = c.close
        return out

    def _resid_signal(self, ctx, current_day: int) -> Optional[int]:
        """Return target side (+1 long / -1 short / 0 flat) from SUI's trailing
        residual z-score, or None if insufficient data. Uses a fixed calendar-day
        grid so the construction is independent of the exact hour of evaluation."""
        need_days = self.beta_window_days + 1  # closes -> beta_window returns
        # grid of fully-completed days ending yesterday (current_day is forming)
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 5) * 24

        sui_candles = ctx.get_candles(self.PRIMARY, lookback=lookback_hours)
        sui_dc = self._daily_closes(sui_candles)
        if any(d not in sui_dc for d in grid):
            return None
        sui_px = np.array([sui_dc[d] for d in grid], dtype=float)
        if np.any(sui_px <= 0):
            return None
        sui_ret = np.diff(np.log(sui_px))  # length beta_window

        # equal-weight basket daily log returns over the same grid
        basket_rows: List[np.ndarray] = []
        for m in self.BASKET:
            dc = self._daily_closes(ctx.get_candles(m, lookback=lookback_hours))
            if any(d not in dc for d in grid):
                continue
            px = np.array([dc[d] for d in grid], dtype=float)
            if np.any(px <= 0):
                continue
            basket_rows.append(np.diff(np.log(px)))
        if len(basket_rows) < self.MIN_BASKET:
            return None
        basket_ret = np.mean(np.vstack(basket_rows), axis=0)  # length beta_window

        # rolling beta of SUI to basket over the window
        bc = basket_ret - basket_ret.mean()
        var_b = float(np.dot(bc, bc))
        if var_b <= 0.0:
            return None
        sc = sui_ret - sui_ret.mean()
        beta = float(np.dot(sc, bc) / var_b)

        resid = sui_ret - beta * basket_ret  # daily idiosyncratic returns
        std_resid = float(np.std(resid))
        if std_resid <= 0.0:
            return None
        # cumulative residual over the trailing horizon, scaled to a z-score
        h = min(self.horizon_days, resid.size)
        cum = float(np.sum(resid[-h:]))
        z = cum / (std_resid * np.sqrt(h))

        if z > self.z_threshold:
            raw = +1
        elif z < -self.z_threshold:
            raw = -1
        else:
            raw = 0
        if not self.continuation:
            raw = -raw
        return raw

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = [c for c in ctx.get_candles(market, lookback=1)
                   if getattr(c, "venue", "pyth") == "pyth"]
        if not candles:
            return None
        return candles[-1].close

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = candle.ts // 86400
        if self._last_day is not None and day == self._last_day:
            return Signal.HOLD  # act once per UTC day
        self._last_day = day

        target = self._resid_signal(ctx, current_day=day)
        if target is None:
            return Signal.HOLD

        cur_side: Optional[Side] = None
        for pos in list(ctx.positions):
            if pos.market == self.PRIMARY:
                cur_side = pos.side

        want = None
        if target > 0:
            want = Side.LONG
        elif target < 0:
            want = Side.SHORT

        # flat target -> close any position
        if want is None:
            if cur_side is not None:
                ctx.close_position(self.PRIMARY)
            return Signal.HOLD

        # already on the right side -> hold
        if cur_side == want:
            return Signal.HOLD
        # flip: close opposite leg first
        if cur_side is not None:
            ctx.close_position(self.PRIMARY)

        price = self._latest_price(ctx, self.PRIMARY)
        equity = ctx.account.equity
        if price is None or price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = self.gross_frac * equity
        ctx.market_order(self.PRIMARY, want, notional / price)
        return Signal.HOLD
