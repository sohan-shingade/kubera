"""INJ weekly overreaction reversion: fade sharp ~1-week moves, long and short.

Mechanism: a mid-cap alt perp (INJ) that moves sharply over a trailing ~1-week
window overshoots fair value. The marginal participant pushing the move is
extrapolative retail using the perp as the leverage vehicle (funding-paying
crowded longs on the way up, panic/forced de-leveraging on the way down). The
desks that would arb the dislocation back (Wintermute/Galaxy-style basis books)
are capacity-limited in a mid-cap name relative to majors, so the repricing is
not instantaneous — it completes over the following ~2-3 days. We measure the
trailing L-hour return, z-score it against its own trailing distribution, and
take a contrarian position (short after an up-overshoot, long after a
down-overshoot), vol-scaled at entry and held until the dislocation has decayed
(|z| < exit). Long and short legs are symmetric; carry partially nets across
the book because we are short the crowded-long overshoots (collect funding) and
long the panic dumps.

All state is a pure function of the hourly candle stream -> deterministic and
reproducible on a re-run at the default 3600s resolution. Turnover is modest
(multi-day holds, 24h minimum hold), so fills are stable across processes.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltWeeklyReversion(Strategy):
    """Fade sharp trailing-L-hour moves on a single alt perp; long and short."""

    EXEC_MARKET = "INJ-PERP"
    MIN_HOLD_HOURS = 24
    Z_WINDOW = 720          # trailing obs for the z-score distribution of the L-hour return

    def __init__(
        self,
        lookback: int = 168,      # L-hour return window (the "weekly" overshoot)
        entry_z: float = 1.5,     # |z| to open a contrarian position
        exit_z: float = 0.25,     # |z| at which the dislocation is considered decayed -> flat
        vol_hours: int = 168,     # trailing window for realized-vol sizing
        target_vol: float = 0.50, # annualized vol target for the position
        size_cap: float = 2.0,    # max gross leverage
    ):
        self.lookback = lookback
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.vol_hours = vol_hours
        self.target_vol = target_vol
        self.size_cap = size_cap
        self._closes: deque = deque(maxlen=lookback + 1)
        self._rets: deque = deque(maxlen=vol_hours)
        self._wins: deque = deque(maxlen=self.Z_WINDOW)  # trailing L-hour returns
        self._prev_close: Optional[float] = None
        self._pos: int = 0            # 0 flat, +1 long, -1 short
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltWeeklyReversion({self.EXEC_MARKET},L{self.lookback}h,"
            f"z{self.entry_z:.1f},x{self.exit_z:.2f})"
        )

    def reset(self) -> None:
        self._closes = deque(maxlen=self.lookback + 1)
        self._rets = deque(maxlen=self.vol_hours)
        self._wins = deque(maxlen=self.Z_WINDOW)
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

    def _zscore(self) -> Optional[float]:
        if len(self._closes) <= self.lookback:
            return None
        w = math.log(self._closes[-1] / self._closes[0])  # L-hour log return
        # z against the trailing distribution of L-hour returns (exclude current obs)
        if len(self._wins) < self.Z_WINDOW:
            self._wins.append(w)
            return None
        n = len(self._wins)
        mean = sum(self._wins) / n
        var = sum((x - mean) ** 2 for x in self._wins) / n
        self._wins.append(w)
        if var <= 0:
            return None
        return (w - mean) / math.sqrt(var)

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

        z = self._zscore()
        if z is None:
            return Signal.HOLD
        ann_vol = self._ann_vol()
        if ann_vol is None:
            return Signal.HOLD

        ts = candle.ts

        # Decide target position from the dislocation state.
        if self._pos == 0:
            if z >= self.entry_z:
                target = -1   # up-overshoot -> fade short
            elif z <= -self.entry_z:
                target = 1    # down-overshoot -> fade long
            else:
                target = 0
        else:
            # in a position: exit when the dislocation has decayed
            target = 0 if abs(z) < self.exit_z else self._pos

        if target == self._pos:
            return Signal.HOLD

        # respect a minimum hold before flipping out of a position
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

        if target != 0 and close > 0:
            frac = min(self.target_vol / ann_vol, self.size_cap)
            size = frac * ctx.account.equity / close
            if size > 0:
                side = Side.LONG if target == 1 else Side.SHORT
                ctx.market_order(self.EXEC_MARKET, side, size)
                self._pos = target
                self._entry_ts = ts
        return Signal.HOLD
