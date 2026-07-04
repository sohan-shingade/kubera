"""Asymmetric alt-perp trend on AVAX-PERP: trade the SHORT leg only.

Time-series trend in alt perps is one-sided. The LONG leg is structurally
taxed: alt perp funding is persistently positive (leverage-seeking retail and
treasury longs crowd the perp, which IS the leverage vehicle), so a long that
rides an uptrend pays carry into a crowded, mean-reverting rally — the long
trend leg is net-negative after funding. The SHORT leg has the mirror frictions
working FOR it: when an alt is in a downtrend, persistent token-unlock supply,
forced de-leveraging of the same crowded longs, and slow information diffusion
keep the drift going, and the short COLLECTS the positive funding instead of
paying it. So we short an alt only while it is in a multi-week downtrend and
stay flat the rest of the time (never long). Position is vol-scaled at entry
and held until the trend flips back up.

This is an out-of-sample validation of the asymmetric-short edge established on
ARB-PERP (sig_arbasymshort). The mechanism and all parameters are FROZEN from
that submission; only the executed market changed (ARB -> AVAX). It also
diversifies the firm's long-heavy paper book (short-biased return stream).
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltAsymShortTrend(Strategy):
    """Short an alt perp only while in a multi-week downtrend; flat otherwise."""

    EXEC_MARKET = "AVAX-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        trend_hours: int = 336,   # downtrend = close < close trend_hours ago
        vol_hours: int = 168,     # trailing window for realized-vol sizing
        target_vol: float = 0.50, # annualized vol target for the position
        size_cap: float = 2.0,    # max gross leverage on the short
    ):
        self.trend_hours = trend_hours
        self.vol_hours = vol_hours
        self.target_vol = target_vol
        self.size_cap = size_cap
        self._closes: deque = deque(maxlen=trend_hours + 1)
        self._rets: deque = deque(maxlen=vol_hours)
        self._prev_close: Optional[float] = None
        self._pos: int = 0           # 0 flat, -1 short
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltAsymShortTrend({self.EXEC_MARKET},T{self.trend_hours}h,"
            f"V{self.vol_hours}h,tv{self.target_vol:.2f},cap{self.size_cap:.1f})"
        )

    def reset(self) -> None:
        self._closes = deque(maxlen=self.trend_hours + 1)
        self._rets = deque(maxlen=self.vol_hours)
        self._prev_close = None
        self._pos = 0
        self._entry_ts = None

    def _ann_vol(self) -> Optional[float]:
        if len(self._rets) < self.vol_hours:
            return None
        n = len(self._rets)
        mean = sum(self._rets) / n
        var = sum((r - mean) ** 2 for r in self._rets) / n
        if var <= 0:
            return None
        return math.sqrt(var) * math.sqrt(24.0 * 365.0)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        close = candle.close
        if self._prev_close is not None and self._prev_close > 0 and close > 0:
            self._rets.append(math.log(close / self._prev_close))
        self._prev_close = close
        self._closes.append(close)

        # need a full trend lookback (trend_hours+1 closes) and a full vol window
        if len(self._closes) <= self.trend_hours:
            return Signal.HOLD
        ann_vol = self._ann_vol()
        if ann_vol is None:
            return Signal.HOLD

        ref = self._closes[0]   # close trend_hours bars ago (deque maxlen = trend_hours+1)
        downtrend = close < ref
        target = -1 if downtrend else 0

        ts = candle.ts
        if target == self._pos:
            return Signal.HOLD
        # respect a minimum hold before flipping out of a short
        if (
            self._pos != 0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.MIN_HOLD_HOURS * 3600
        ):
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
            self._entry_ts = None

        if target == -1 and close > 0:
            frac = min(self.target_vol / ann_vol, self.size_cap)
            size = frac * ctx.account.equity / close
            if size > 0:
                ctx.market_order(self.EXEC_MARKET, Side.SHORT, size)
                self._pos = -1
                self._entry_ts = ts
        return Signal.HOLD
