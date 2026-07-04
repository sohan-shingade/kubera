"""Regime-conditional long of an equal-weight alt-perp basket.

Hold an equal-weight long basket of alt perps ONLY when the basket's trailing
realized DOWNSIDE-semivariance (over W days of daily basket returns) is in its
high regime -- above the trailing median of basket RSV over a long lookback --
and flat otherwise. Rebalanced weekly to equal-dollar legs.

Economic driver: the downside-variance risk premium. In high basket-downside-vol
states, levered-long alt holders on Hyperliquid de-risk (the perp is the leverage
vehicle); the HL liquidation engine forces price-insensitive selling and the
marginal risk-bearer (HLP inventory + a few basis desks) is capacity-constrained
exactly when realized downside vol spikes, so it demands compensation to warehouse
the risk. Single-name RSV-long flips sign because idiosyncratic crash/continue
noise swamps the systematic premium; the equal-weight basket diversifies the
idiosyncratic part and isolates the systematic downside-risk premium.

Daily returns are aggregated in-strategy from the hourly feed so the construct is
identical under hourly re-runs. The regime gate is trailing-only (no look-ahead).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBasketSemivarLong(Strategy):
    """Equal-weight long alt basket, gated on high trailing basket downside-RSV."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "BONK-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "JUP-PERP",
        "LINK-PERP",
        "OP-PERP",
        "PYTH-PERP",
        "RENDER-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "WIF-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to form the basket factor

    def __init__(
        self,
        rsv_window_days: int = 30,
        regime_lookback_days: int = 180,
        regime_pctile: float = 50.0,
        rebalance_hours: int = 168,
        gross_frac: float = 0.40,
    ):
        self.rsv_window_days = rsv_window_days
        self.regime_lookback_days = regime_lookback_days
        self.regime_pctile = regime_pctile
        self.rebalance_hours = rebalance_hours
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltBasketSemivarCalmLong(W{self.rsv_window_days}d,"
            f"lb{self.regime_lookback_days}d,p{self.regime_pctile:.0f},"
            f"rb{self.rebalance_hours}h)"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _basket_daily_returns(self, ctx, current_day: int, n_days: int):
        """Equal-weight basket daily log-returns over the last n_days, on a fixed
        calendar-day grid ending at the last completed UTC day. Names missing any
        grid day are skipped. Returns (basket_rets: np.ndarray, names: List[str])
        or (None, None) if breadth < MIN_NAMES."""
        need_days = n_days + 1  # closes -> n_days returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        rows: List[List[float]] = []
        names: List[str] = []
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
            names.append(m)
            rows.append(row)

        if len(names) < self.MIN_NAMES:
            return None, None

        rets = np.diff(np.log(np.array(rows, dtype=float)), axis=1)  # N x T
        basket = rets.mean(axis=0)  # equal-weight basket daily return, length n_days
        return basket, names

    @staticmethod
    def _downside_semivar(rets: np.ndarray) -> float:
        """Realized downside semivariance: mean of squared negative returns."""
        neg = rets[rets < 0.0]
        if neg.size == 0:
            return 0.0
        return float(np.mean(neg * neg))

    def _regime_on(self, ctx, current_day: int) -> Optional[bool]:
        """True if current trailing-W RSV is above the trailing-pctile of RSV
        computed over the regime lookback. Trailing-only (no look-ahead)."""
        W = self.rsv_window_days
        L = self.regime_lookback_days
        # Need W returns for the current RSV, plus L daily RSV history -> need
        # W + L returns total -> W + L + 1 closes.
        basket, names = self._basket_daily_returns(ctx, current_day, n_days=W + L)
        if basket is None:
            return None
        # basket has length W + L. Build a rolling-W RSV series of length L+1.
        rsv_series = []
        for end in range(W, len(basket) + 1):
            window = basket[end - W : end]
            rsv_series.append(self._downside_semivar(window))
        rsv_series = np.array(rsv_series, dtype=float)  # length L+1
        if rsv_series.size < 2:
            return None
        current_rsv = rsv_series[-1]
        hist = rsv_series[:-1]  # trailing history, excludes current
        thresh = float(np.percentile(hist, self.regime_pctile))
        return bool(current_rsv < thresh)

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    def _available_names(self, ctx, current_day: int) -> List[str]:
        grid_day = current_day - 1
        lookback_hours = 5 * 24
        out = []
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if grid_day in dc and dc[grid_day] > 0:
                out.append(m)
        return out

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

        current_day = ts // 86400
        on = self._regime_on(ctx, current_day)
        if on is None:
            return Signal.HOLD  # insufficient history, do not touch book

        self._last_rebalance_ts = ts

        if not on:
            # Calm regime -> flat. Close any open legs.
            for pos in list(ctx.positions):
                ctx.close_position(pos.market)
            return Signal.HOLD

        # High-downside-vol regime -> equal-weight long basket.
        names = self._available_names(ctx, current_day)
        if len(names) < self.MIN_NAMES:
            for pos in list(ctx.positions):
                ctx.close_position(pos.market)
            return Signal.HOLD

        target = set(names)
        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if m not in target or pos.side != Side.LONG:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / len(names)
        for m in names:
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, Side.LONG, leg_notional / price)

        return Signal.HOLD
