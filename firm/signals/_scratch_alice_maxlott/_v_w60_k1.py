"""Dollar-neutral alt-panel lottery (MAX-effect) anomaly.

Within a 16-name alt-perp panel, rank names by recent "lottery-ness" -- the mean
of the top-`maxk` daily log-returns over a trailing `window`-day window. Go long
the LOWEST-lottery names and short the HIGHEST-lottery names, equal-dollar,
rebalanced weekly. Lottery-seeking retail/degen perp flow over-pays for fresh
right-tail (moonshot) exposure, so high-MAX names are structurally over-priced and
subsequently under-perform (Bali, Cakici, Whitelaw 2011, the MAX effect). The
arbitrageur who would fade a just-pumped lottery name must short a thin, hot-borrow,
wide-funding token, so the overpricing is not cheaply arbed away. Daily returns are
aggregated in-strategy from the hourly feed, ranks are slow (weekly) and held
positions are kept when their side is unchanged, so the construct is deterministic
and bit-identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltLotteryMax(Strategy):
    """Long bottom-K / short top-K alt perps by trailing MAX (lottery) measure."""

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

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        window_days: int = 60,
        maxk: int = 1,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.window_days = window_days
        self.maxk = maxk
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltLotteryMax(w{self.window_days}d,k{self.maxk},"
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

    def _panel_max(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Lottery measure per available name = mean of the top-`maxk` daily
        log-returns over the trailing window. Uses a fixed calendar-day grid
        ending at the last fully completed UTC day; names missing any day on the
        grid are skipped this rebalance. None if breadth < MIN_NAMES."""
        need_days = self.window_days + 1  # closes -> window_days returns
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
        k = max(1, min(self.maxk, rets.shape[1]))
        measure: Dict[str, float] = {}
        for i, m in enumerate(names):
            top = np.sort(rets[i])[-k:]  # k largest daily log-returns
            measure[m] = float(top.mean())
        return measure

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

        measure = self._panel_max(ctx, current_day=ts // 86400)
        if measure is None:
            return Signal.HOLD

        ranked = sorted(measure, key=measure.get)  # ascending: low MAX -> high MAX
        longs = set(ranked[: self.n_legs])          # lowest lottery: long
        shorts = set(ranked[-self.n_legs :])        # highest lottery: short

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
