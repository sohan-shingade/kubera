"""Dollar-neutral alt-panel low-volatility anomaly.

Within a 12-name alt-perp panel, rank names by trailing realized volatility of
daily log returns. Long the lowest-vol names, short the highest-vol names,
equal-dollar, rebalanced weekly with rank-hysteresis. Perps are the retail
leverage/lottery vehicle: leverage-constrained, lottery-seeking flow crowds the
highest-realized-vol names (WIF/BONK/DOGE) and pays peak funding to hold them,
depressing their risk-adjusted return; low-vol names (BNB/LINK/XRP) are
under-owned. Daily returns are aggregated in-strategy from the hourly feed so the
construct is identical under hourly re-runs. Dollar-neutral L/S keeps drawdown
bounded (Gate-D safe). A held name keeps its sleeve until its rank leaves the
(n_legs + hysteresis) band, which removes K-boundary churn and makes the bridge
order/fill stream deterministic across processes.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltLowVolAnomaly(Strategy):
    """Long bottom-K / short top-K alt perps by trailing realized volatility."""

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
        "WIF-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        vol_window_days: int = 30,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
        hysteresis: int = 2,
    ):
        self.vol_window_days = vol_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        # A held name keeps its sleeve until its rank leaves the (n_legs +
        # hysteresis) band. Kills K-boundary churn -> deterministic order stream.
        self.hysteresis = hysteresis
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltLowVolAnomaly(w{self.vol_window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},h{self.hysteresis},"
            f"g{self.gross_frac:.2f})"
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

    def _panel_vols(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Realized vol (std of daily log returns) of each available name over
        the trailing window, on a fixed calendar-day grid ending at the last
        fully completed UTC day. Names missing any grid day are skipped this
        rebalance. None if breadth < MIN_NAMES."""
        need_days = self.vol_window_days + 1  # closes -> vol_window returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        vols: Dict[str, float] = {}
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
            sd = float(np.std(rets))
            if sd <= 0.0:
                continue
            vols[m] = sd

        if len(vols) < self.MIN_NAMES:
            return None
        return vols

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

        vols = self._panel_vols(ctx, current_day=ts // 86400)
        if vols is None:
            return Signal.HOLD

        ranked = sorted(vols, key=vols.get)  # ascending vol
        n = len(ranked)
        band = self.n_legs + self.hysteresis
        low_core = set(ranked[: self.n_legs])  # firm longs (lowest vol)
        high_core = set(ranked[-self.n_legs :])  # firm shorts (highest vol)
        low_band = set(ranked[:band])  # keep-long zone
        high_band = set(ranked[-band:])  # keep-short zone

        # Current book by side.
        cur_long = {p.market for p in ctx.positions if p.side == Side.LONG}
        cur_short = {p.market for p in ctx.positions if p.side == Side.SHORT}

        # Hysteresis: held name keeps its sleeve while still in its band.
        target_long = (low_core | (cur_long & low_band)) - high_band
        target_short = (high_core | (cur_short & high_band)) - low_band

        # If hysteresis let more than n_legs accumulate, trim to the n_legs
        # most-extreme by rank (deterministic: rank order is total).
        rank_pos = {m: i for i, m in enumerate(ranked)}
        if len(target_long) > self.n_legs:
            target_long = set(sorted(target_long, key=lambda m: rank_pos[m])[: self.n_legs])
        if len(target_short) > self.n_legs:
            target_short = set(
                sorted(target_short, key=lambda m: rank_pos[m], reverse=True)[: self.n_legs]
            )

        target_side = {}
        for m in target_long:
            target_side[m] = Side.LONG
        for m in target_short:
            target_side[m] = Side.SHORT

        # Close positions that left the book or flipped side; keep the rest.
        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        # Open new legs at equal-dollar notional, in deterministic rank order.
        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m in sorted(target_side, key=lambda x: rank_pos[x]):
            if m in held:
                continue
            side = target_side[m]
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
