"""Diversified vol-scaled time-series momentum across the 3 major perps.

Each leg (BTC, ETH, SOL) independently goes long when its trailing ~2-week log
return is positive and short when negative, with per-leg exposure inversely
scaled by that leg's realized vol (vol targeting) and capped. Legs are
equal-risk-weighted so the book holds ~1x gross spread over three low-correlated
trends rather than concentrating in one name.

Mechanism: trend-following premium harvested as a managed-futures basket. Levered
perp desks and vol-target CTAs add into established moves; forced de-risking in
high-rv states propagates them. Inverse-vol scaling cuts exposure when crash risk
concentrates. Diversifying across three majors smooths the equity curve — the
single-name trend Sharpe is regime-fragile, the basket is the durable expression.
"""

from collections import deque
from typing import Dict, List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class _Leg:
    __slots__ = ("closes", "rets", "s", "ss", "prev", "exposure", "entry_ts")

    def __init__(self):
        self.closes: deque = deque()
        self.rets: deque = deque()
        self.s = 0.0
        self.ss = 0.0
        self.prev: Optional[float] = None
        self.exposure = 0.0
        self.entry_ts: Optional[int] = None


class MajorsVolScaledTSMom(Strategy):
    """Equal-risk vol-scaled TSMOM basket across BTC/ETH/SOL-PERP."""

    MARKETS = ["BTC-PERP", "ETH-PERP", "SOL-PERP"]
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        lookback: int = 336,
        vol_window: int = 336,
        target_rv: float = 0.012,
        cap: float = 1.5,
        grid: float = 0.5,
        rebal_band: float = 0.5,
    ):
        self.lookback = lookback
        self.vol_window = vol_window
        self.target_rv = target_rv
        self.cap = cap
        self.grid = grid
        self.rebal_band = rebal_band
        self._legs: Dict[str, _Leg] = {m: _Leg() for m in self.MARKETS}
        self._w = 1.0 / len(self.MARKETS)

    @property
    def name(self) -> str:
        return (
            f"MajorsVolScaledTSMom(L{self.lookback}h,V{self.vol_window}h,"
            f"cap{self.cap:g},g{self.grid:g})"
        )

    def reset(self) -> None:
        self._legs = {m: _Leg() for m in self.MARKETS}

    def _push(self, leg: _Leg, close: float):
        leg.closes.append(close)
        if len(leg.closes) > self.lookback + 1:
            leg.closes.popleft()
        if leg.prev is not None and leg.prev > 0 and close > 0:
            r = math.log(close / leg.prev)
            leg.rets.append(r)
            leg.s += r
            leg.ss += r * r
            if len(leg.rets) > self.vol_window:
                old = leg.rets.popleft()
                leg.s -= old
                leg.ss -= old * old
        leg.prev = close
        if len(leg.closes) < self.lookback + 1 or len(leg.rets) < self.vol_window:
            return None, None
        mom = math.log(leg.closes[-1] / leg.closes[0])
        n = len(leg.rets)
        mean = leg.s / n
        var = max(leg.ss / n - mean * mean, 0.0)
        return mom, var ** 0.5

    def _target(self, mom: float, rv: float) -> float:
        if mom == 0.0:
            return 0.0
        sign = 1.0 if mom > 0 else -1.0
        mag = self.cap if rv <= 0 else min(self.target_rv / rv, self.cap)
        raw = sign * mag * self._w
        return round(raw / self.grid) * self.grid

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        for m in self.MARKETS:
            bars = ctx.get_candles(m, lookback=self.lookback + 2)
            if not bars:
                continue
            leg = self._legs[m]
            close = bars[-1].close
            mom, rv = self._push(leg, close)
            if mom is None:
                continue
            tgt = self._target(mom, rv)
            if abs(tgt - leg.exposure) < self.rebal_band:
                continue
            if (
                leg.exposure != 0.0
                and leg.entry_ts is not None
                and ts - leg.entry_ts < self.MIN_HOLD_HOURS * 3600
            ):
                continue
            if close <= 0:
                continue
            if leg.exposure != 0.0:
                ctx.close_position(m)
                leg.exposure = 0.0
                leg.entry_ts = None
            if tgt != 0.0:
                size = abs(tgt) * ctx.account.equity / close
                if size > 0:
                    side = Side.LONG if tgt > 0 else Side.SHORT
                    ctx.market_order(m, side, size)
                    leg.exposure = tgt
                    leg.entry_ts = ts
        return Signal.HOLD
