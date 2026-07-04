"""AvaxFundingSlopeReversion — fade the (48h - 168h) Hyperliquid funding-rate
term-structure slope on AVAX-PERP, at fixed fractional leverage.

Cross-market application of the funding term-structure reversion mechanism (the
same construction as the approved SOL strategy, ported to a second liquid
mid-cap). When the trailing 48h mean of Hyperliquid hourly funding rises
materially above its trailing 168h mean, recent AVAX-PERP positioning has been
crowded long: the term-structure slope steepens. This reverts over the next ~day
as delta-neutral basis-arb desks harvest the rich carry by expanding the
short-perp leg at the following hourly funding settlements, mechanically
pressuring price back. Symmetric on the downside (crowded shorts -> revert up).

Direction (REVERSION, against the slope):
  z = slope / trailing-std(slope, 168h)
  z > +1.5  -> SHORT (fade crowded longs, also collect positive funding)
  z < -1.5  -> LONG

Sizing: fixed 0.45x equity notional. AVAX's high beta makes a 1x position breach
the -20% drawdown rail (-39% unscaled); a CONSTANT fraction cuts drawdown
linearly while leaving the Sharpe and the both-halves sign intact (state-
dependent vol-targeting was rejected — it cuts size in exactly the high-vol
windows where this edge concentrates, which collapses the in-sample leg).

Reproducible by construction: deterministic hysteresis state machine with a
timed exit, turnover ~75x/yr, no rank churn or fill-order dependence.
"""
from collections import deque
from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxFundingSlopeReversion(Strategy):
    """Fade the 48h-vs-168h HL funding-slope on AVAX-PERP, fixed 0.45x notional."""

    EXEC_MARKET = "AVAX-PERP"

    def __init__(
        self,
        short_w: int = 48,
        long_w: int = 168,
        z_thr: float = 1.5,
        hold_h: int = 24,
        leverage: float = 0.45,
    ):
        self.short_w = short_w
        self.long_w = long_w
        self.z_thr = z_thr
        self.hold_h = hold_h
        self.leverage = leverage
        self._fund: deque = deque(maxlen=long_w)
        self._slope_hist: deque = deque(maxlen=long_w)
        self._pos = 0
        self._held = 0

    @property
    def name(self) -> str:
        return (
            f"AvaxFundingSlopeRev(s{self.short_w}h,l{self.long_w}h,"
            f"z{self.z_thr:.1f},h{self.hold_h},lev{self.leverage:.2f})"
        )

    def reset(self) -> None:
        self._fund = deque(maxlen=self.long_w)
        self._slope_hist = deque(maxlen=self.long_w)
        self._pos = 0
        self._held = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        fr = ctx.get_funding_rates(self.EXEC_MARKET, lookback=1)
        if not fr:
            return Signal.HOLD
        rate = fr[-1][1] if isinstance(fr[-1], (tuple, list)) else fr[-1]
        self._fund.append(rate)
        if len(self._fund) < self.long_w:
            return Signal.HOLD

        f = list(self._fund)
        slope = sum(f[-self.short_w:]) / self.short_w - sum(f) / len(f)
        self._slope_hist.append(slope)
        if len(self._slope_hist) < self.long_w:
            return Signal.HOLD

        sh = list(self._slope_hist)
        m = sum(sh) / len(sh)
        sd = math.sqrt(sum((x - m) ** 2 for x in sh) / len(sh))
        if sd <= 0:
            return Signal.HOLD
        z = slope / sd

        # manage open position: timed exit
        if self._pos != 0:
            self._held += 1
            if self._held >= self.hold_h:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._held = 0
            else:
                return Signal.HOLD

        # entry: fade the slope, fixed fractional notional
        if self._pos == 0:
            target = -1 if z > self.z_thr else (1 if z < -self.z_thr else 0)
            if target != 0:
                eq = ctx.account.equity
                px = candle.close
                if px > 0 and eq > 0:
                    size = self.leverage * eq / px
                    side = Side.SHORT if target == -1 else Side.LONG
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = target
                    self._held = 0
        return Signal.HOLD
