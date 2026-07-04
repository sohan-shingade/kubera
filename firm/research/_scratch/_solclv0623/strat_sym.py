"""Symmetric daily close-location-value (CLV) reversion — long/short, regime-neutral.

Hypothesis: a daily bar closing near its LOW (low CLV) is forced/impatient taker
selling overshooting the session low -> reverts UP; a bar closing near its HIGH
(high CLV) is late-chaser demand exhaustion -> reverts DOWN. Trading BOTH legs
makes the strategy regime-neutral: the long-low-CLV leg pays in up regimes, the
short-high-CLV leg pays in down regimes. Hold the current side between signals
(continuous deployment). HL HLP / passive spot flow supplies the mean-reverting
liquidity on both sides.

Daily CLV bucketing from the completed prior UTC day (no look-ahead); position
reconciled via ctx.market_order on the first bar of each new UTC day. Market-
agnostic: trades whatever single market the universe supplies (candle.market).
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

_DAY_S = 86400


class SymClvReversion(Strategy):
    """Long after a low-CLV day, short after a high-CLV day; hold between."""

    def __init__(self, enter: float = 0.25, exit: float = 0.75, notional_pct: float = 0.5):
        self.enter = enter
        self.exit = exit
        self.notional_pct = notional_pct
        self.reset()

    @property
    def name(self) -> str:
        return f"SymClvReversion(lo{self.enter},hi{self.exit})"

    def reset(self) -> None:
        self._cur_day: Optional[int] = None
        self._h: float = 0.0
        self._l: float = 0.0
        self._c: float = 0.0
        self._target: int = 0  # -1 short, 0 flat, +1 long

    def _cur_side(self, ctx, market: str) -> int:
        for p in ctx.positions:
            if p.market == market and abs(p.size) > 1e-12:
                return 1 if p.size > 0 else -1
        return 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = int(candle.ts // _DAY_S)

        if self._cur_day is None:
            self._cur_day = day
            self._h, self._l, self._c = candle.high, candle.low, candle.close
            return Signal.HOLD

        if day == self._cur_day:
            if candle.high > self._h:
                self._h = candle.high
            if candle.low < self._l:
                self._l = candle.low
            self._c = candle.close
            return Signal.HOLD

        # New UTC day: finalize prior day's CLV and update target side.
        rng = self._h - self._l
        clv = (self._c - self._l) / rng if rng > 0 else 0.5
        if clv < self.enter:
            self._target = 1
        elif clv > self.exit:
            self._target = -1
        # else: hold current target

        market = candle.market
        cur = self._cur_side(ctx, market)
        if self._target != 0 and cur != self._target:
            if cur != 0:
                ctx.close_position(market)
            equity = float(getattr(ctx.account, "equity", 0.0))
            if equity > 0:
                size_units = (self.notional_pct * equity) / max(candle.close, 1e-9)
                if size_units > 0:
                    side = Side.LONG if self._target == 1 else Side.SHORT
                    ctx.market_order(market, side, size_units, venue="hyperliquid")

        self._cur_day = day
        self._h, self._l, self._c = candle.high, candle.low, candle.close
        return Signal.HOLD
