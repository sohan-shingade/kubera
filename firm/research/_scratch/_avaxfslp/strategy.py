"""AvaxFundingSlopeReversion — fade the (24h - 168h) Hyperliquid funding-rate
slope on AVAX-PERP, vol-scaled.

Cross-market test of the funding term-structure reversion mechanism (the same
24h-vs-168h slope used by the approved SOL strategy). When the trailing 24h mean
of HL hourly funding rises materially above its trailing 168h mean, recent
AVAX-PERP positioning has been crowded long (the funding term-structure
steepens). This reverts over the next ~day as basis-arb desks harvest the rich
carry by expanding the short-perp leg at the following hourly settlements,
mechanically pressuring price back. Symmetric on the downside.

Direction (REVERSION, against the slope):
  slope > +z_thr*sd  -> SHORT (longs crowded, collect funding while fading)
  slope < -z_thr*sd  -> LONG

Position is vol-scaled (target annualized vol / trailing realized vol, capped)
so AVAX's high beta does not blow the drawdown rail, then held for a fixed
window. Reproducible by construction: deterministic hysteresis + timed exit,
turnover well under 200x.
"""
from collections import deque
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxFundingSlopeReversion(Strategy):
    EXEC_MARKET = "AVAX-PERP"

    def __init__(self, short_w: int = 24, long_w: int = 168,
                 z_thr: float = 1.5, hold_h: int = 24,
                 vol_w: int = 168, target_vol: float = 0.45,
                 size_cap: float = 1.5):
        self.short_w = short_w
        self.long_w = long_w
        self.z_thr = z_thr
        self.hold_h = hold_h
        self.vol_w = vol_w
        self.target_vol = target_vol
        self.size_cap = size_cap
        self._fund: deque = deque(maxlen=long_w)
        self._slope_hist: deque = deque(maxlen=long_w)
        self._rets: deque = deque(maxlen=vol_w)
        self._prev_close: Optional[float] = None
        self._pos = 0
        self._held = 0

    @property
    def name(self) -> str:
        return (f"AvaxFundingSlopeRev(s{self.short_w}h,l{self.long_w}h,"
                f"z{self.z_thr:.1f},h{self.hold_h},tv{self.target_vol:.2f})")

    def reset(self) -> None:
        self._fund = deque(maxlen=self.long_w)
        self._slope_hist = deque(maxlen=self.long_w)
        self._rets = deque(maxlen=self.vol_w)
        self._prev_close = None
        self._pos = 0
        self._held = 0

    def _ann_vol(self) -> Optional[float]:
        if len(self._rets) < self.vol_w:
            return None
        n = len(self._rets)
        m = sum(self._rets) / n
        var = sum((r - m) ** 2 for r in self._rets) / n
        if var <= 0:
            return None
        return math.sqrt(var) * math.sqrt(24.0 * 365.0)

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD

        close = candle.close
        if self._prev_close is not None and self._prev_close > 0 and close > 0:
            self._rets.append(math.log(close / self._prev_close))
        self._prev_close = close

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

        # entry (fade the slope), vol-scaled
        if self._pos == 0:
            target = -1 if z > self.z_thr else (1 if z < -self.z_thr else 0)
            if target != 0:
                ann_vol = self._ann_vol()
                if ann_vol is None or close <= 0:
                    return Signal.HOLD
                frac = min(self.target_vol / ann_vol, self.size_cap)
                size = frac * ctx.account.equity / close
                if size > 0:
                    side = Side.SHORT if target == -1 else Side.LONG
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = target
                    self._held = 0
        return Signal.HOLD
