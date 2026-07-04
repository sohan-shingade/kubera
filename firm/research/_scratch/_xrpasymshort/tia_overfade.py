"""TiaOverreactionFade — daily mean-reversion of TIA-PERP after multi-sigma moves.

Aggregates the hourly candle stream into daily log-closes internally (the bridge
re-runs at hourly resolution by default), computes a 20-day z-score of the daily
log close vs its trailing baseline, and FADES extremes: SHORT when z > 1.5, LONG
when z < -1.5, held for a fixed 3-day timer. Single market, Hyperliquid.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy

_DAY = 86400


class TiaOverreactionFade(Strategy):
    def __init__(self, window_days: int = 20, z: float = 1.5, hold_days: int = 3):
        self.window_days = window_days
        self.z = z
        self.hold_days = hold_days
        self.reset()

    @property
    def name(self) -> str:
        return f"TiaOverreactionFade(W{self.window_days}d,z{self.z},H{self.hold_days}d)"

    def reset(self) -> None:
        self._daily_close: List[float] = []
        self._cur_day = None
        self._cur_close = None
        self._hold = 0
        self._dir = 0  # +1 long, -1 short, 0 flat

    def _market(self, ctx) -> str:
        try:
            if ctx is not None and getattr(ctx, "markets", None):
                return ctx.markets[0]
        except Exception:
            pass
        return "TIA-PERP"

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        day = (candle.ts // _DAY) * _DAY
        # Roll daily bar: when a new UTC day starts, commit the prior day's close.
        if self._cur_day is None:
            self._cur_day = day
        if day != self._cur_day:
            self._daily_close.append(self._cur_close)
            self._cur_day = day
            # advance the hold timer once per completed day
            if self._hold > 0:
                self._hold -= 1
                if self._hold == 0 and ctx is not None and self._dir != 0:
                    ctx.close_position(self._market(ctx))
                    self._dir = 0
        self._cur_close = candle.close

        closes = self._daily_close
        if len(closes) < self.window_days + 1:
            return Signal.HOLD
        if self._hold > 0:
            return Signal.HOLD  # in a timed position, wait it out

        win = np.log(np.array(closes[-self.window_days:], dtype=float))
        m = win.mean()
        s = win.std()
        if s == 0:
            return Signal.HOLD
        zz = (np.log(closes[-1]) - m) / s

        if ctx is None:
            # IR-only proxy path (shouldn't happen on the bridge)
            if zz > self.z:
                return Signal.SELL
            if zz < -self.z:
                return Signal.BUY
            return Signal.HOLD

        mkt = self._market(ctx)
        equity = getattr(getattr(ctx, "account", None), "equity", 0.0) or 0.0
        price = candle.close
        size = (0.9 * equity / price) if price > 0 else 0.0
        if size <= 0:
            return Signal.HOLD

        if zz > self.z:
            ctx.market_order(mkt, Side.SHORT, size)
            self._dir = -1
            self._hold = self.hold_days
        elif zz < -self.z:
            ctx.market_order(mkt, Side.LONG, size)
            self._dir = 1
            self._hold = self.hold_days
        return Signal.HOLD
