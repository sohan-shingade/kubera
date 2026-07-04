"""Dollar-neutral alt-panel betting-against-downside-volatility.

Within an 11-name alt-perp panel, rank names by the realized *downside*
volatility of their daily returns over a trailing window (std of negative
daily log-returns only). Long the lowest-downside-vol names, short the
highest, equal-dollar, rebalanced every 10 days.

Mechanism: leverage-seeking perp longs concentrate in the names that have
been crashing hardest (the perp is the cheap leverage vehicle for chasing a
bounce), and forced HL-liquidation engines keep re-supplying those same
high-downside-vol names with taker sell flow. The crash-prone cohort is
structurally over-owned by levered longs and repeatedly re-liquidated, so it
carries a negative risk premium versus the resilient low-downside-vol cohort,
which patient basis desks (Wintermute/Cumberland) are happy to hold. This is
NOT total-vol (BAV) or beta (BAB): it conditions only on the *down* tail, so a
name can be high total-vol but low downside-vol (steady grinder) and still sit
in the long book. Daily returns are aggregated in-strategy from the hourly
feed so the construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBetAgainstDownsideVol(Strategy):
    """Long bottom-K / short top-K alt perps by trailing downside volatility."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "OP-PERP",
        "SEI-PERP",
        "INJ-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        dvol_window_days: int = 60,
        rebalance_hours: int = 240,
        n_legs: int = 4,
        gross_frac: float = 0.60,
    ):
        self.dvol_window_days = dvol_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltBetAgainstDownsideVol(w{self.dvol_window_days}d,"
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

    def _panel_downside_vol(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Downside volatility (std of negative daily log-returns) for each
        available name over the trailing window. Uses a fixed calendar-day grid
        ending at the last fully completed UTC day; names missing any day on the
        grid are skipped this rebalance. None if breadth < MIN_NAMES."""
        need_days = self.dvol_window_days + 1  # closes -> dvol_window returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        names: List[str] = []
        closes: List[List[float]] = []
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
            closes.append(row)

        if len(names) < self.MIN_NAMES:
            return None

        rets = np.diff(np.log(np.array(closes, dtype=float)), axis=1)  # N x T
        dvol: Dict[str, float] = {}
        for i, m in enumerate(names):
            neg = rets[i][rets[i] < 0.0]
            if neg.size < 2:
                # No (or trivial) downside in window -> maximally resilient.
                dvol[m] = 0.0
            else:
                dvol[m] = float(neg.std())
        return dvol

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

        dvol = self._panel_downside_vol(ctx, current_day=ts // 86400)
        if dvol is None:
            return Signal.HOLD

        ranked = sorted(dvol, key=dvol.get)  # ascending: low downside-vol first
        longs = set(ranked[: self.n_legs])
        shorts = set(ranked[-self.n_legs :])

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
