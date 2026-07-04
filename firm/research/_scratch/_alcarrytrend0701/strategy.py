"""FundingTermStructureReversal — fade the trailing-z of the (24h-336h) HL funding slope.

On a single liquid alt-PERP, compute the funding term-structure SLOPE = mean(hourly
funding over short_h) - mean(hourly funding over long_h), z-score it on a trailing
z_window, and FADE extremes: when slope-z >= z_in the 24h funding has spiked above its
336h base (crowded longs just built) -> go SHORT; when slope-z <= -z_in -> go LONG.
Hold with hysteresis until |slope-z| <= z_out or max_hold_h elapses.

Mechanism: HL funding settles hourly; delta-neutral basis-arb desks (Wintermute,
Cumberland, GSR) earn it. A fast spike of 24h funding above the 336h base marks a
crowded leveraged-long build the thin mid-cap-alt arb cohort has not yet faded; it
mean-reverts as the funding cost bleeds late longs and arb desks resize inventory over
the next cycles. Scale-free z-score transfers across alts with different funding
magnitudes. Second-order term-structure signal, not the raw funding level.

All stats trailing-only (rolling means + trailing z). Funding snapshot query does not
filter venue -> dedupe funding history by ts in-strategy. Deterministic transitions on
trailing quantities -> reproduces on the bridge.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class FundingTermStructureReversal(Strategy):
    """Fade the trailing-z of the (short-long) HL funding-rate slope on one alt-PERP."""

    MARKET = "AVAX-PERP"

    def __init__(
        self,
        short_h: int = 24,
        long_h: int = 336,
        z_window_h: int = 336,
        z_in: float = 1.5,
        z_out: float = 0.5,
        max_hold_h: int = 24,
        position_size_pct: float = 0.20,
    ):
        self.short_h = short_h
        self.long_h = long_h
        self.z_window_h = z_window_h
        self.z_in = z_in
        self.z_out = z_out
        self.max_hold_h = max_hold_h
        self.position_size_pct = position_size_pct
        self._current_side: Optional[Side] = None
        self._entry_ts: Optional[int] = None
        self._last_eval_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"FundingTermStructureReversal({self.MARKET},s{self.short_h}h,"
            f"l{self.long_h}h,zw{self.z_window_h}h,zin{self.z_in:g},zout{self.z_out:g},"
            f"H{self.max_hold_h})"
        )

    def reset(self) -> None:
        self._current_side = None
        self._entry_ts = None
        self._last_eval_ts = None

    def _dedup_rates(self, ctx) -> list:
        raw = ctx.get_funding_rates(self.MARKET, lookback=(self.long_h + self.z_window_h) * 4)
        if not raw:
            return []
        seen: set = set()
        out: list = []
        for tup in raw:
            if not tup or len(tup) < 2:
                continue
            rts = int(tup[0])
            if rts in seen:
                continue
            seen.add(rts)
            out.append((rts, float(tup[1])))
        return out

    def _slope_series(self, rates: list) -> list:
        """Trailing (short-mean - long-mean) funding slope, one value per bar that has
        long_h history. Uses simple rolling sums; returns the last z_window_h values."""
        n = len(rates)
        vals = [r for _, r in rates]
        need = self.long_h + self.z_window_h
        if n < need:
            return []
        slopes: list = []
        # compute slope for the last z_window_h bars (each needs long_h lookback)
        for i in range(n - self.z_window_h, n):
            long_win = vals[i - self.long_h + 1 : i + 1]
            short_win = vals[i - self.short_h + 1 : i + 1]
            if len(long_win) < self.long_h or len(short_win) < self.short_h:
                return []
            slopes.append(sum(short_win) / self.short_h - sum(long_win) / self.long_h)
        return slopes

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None or candle.market != self.MARKET:
            return Signal.HOLD

        ts = int(candle.ts)
        if self._last_eval_ts is not None and ts == self._last_eval_ts:
            return Signal.HOLD
        self._last_eval_ts = ts

        rates = self._dedup_rates(ctx)
        slopes = self._slope_series(rates)
        if len(slopes) < self.z_window_h:
            return Signal.HOLD

        mu = sum(slopes) / len(slopes)
        var = sum((s - mu) ** 2 for s in slopes) / len(slopes)
        sd = var ** 0.5
        if sd <= 0.0:
            return Signal.HOLD
        z = (slopes[-1] - mu) / sd

        # Target side: fade the slope extreme.
        if z >= self.z_in:
            target = Side.SHORT
        elif z <= -self.z_in:
            target = Side.LONG
        else:
            target = None

        # Manage an open position with hysteresis + time stop.
        if self._current_side is not None:
            held_h = (ts - int(self._entry_ts or ts)) // 3600
            revert = abs(z) <= self.z_out
            if held_h >= self.max_hold_h or revert:
                ctx.close_position(self.MARKET)
                self._current_side = None
                self._entry_ts = None
            return Signal.HOLD

        if target is None:
            return Signal.HOLD

        close = float(candle.close)
        if close <= 0.0:
            return Signal.HOLD
        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 10_000.0
        size = (float(equity) * self.position_size_pct) / close
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(self.MARKET, target, size)
        self._current_side = target
        self._entry_ts = ts
        return Signal.HOLD
