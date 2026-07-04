"""XRP-PERP day-of-week calendar long/short timer.

Crypto perp returns carry a persistent weekly seasonal: mid-week (Wednesday)
and Saturday are systematically strong, while Tuesday and Sunday are weak. The
driver is the funding/settlement and liquidity calendar plus retail flow timing
on Hyperliquid and CEX cross-margin venues: weekend liquidity is thin and
retail-flow-driven (Saturday bid), the mid-week sees the largest derivative
positioning rebuild after the Monday CME-gap digestion, and the Tuesday/Sunday
troughs coincide with de-risking into low-liquidity windows. We hold a LONG on
the historically strong weekdays and a SHORT on the historically weak weekdays,
vol-scaled, and stay flat on neutral days. Fully pre-registered fixed schedule;
no per-day threshold tuning.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class CalendarDOWTimer(Strategy):
    """Long strong weekdays / short weak weekdays on XRP-PERP, vol-scaled."""

    EXEC_MARKET = "XRP-PERP"
    LONG_DOWS = (2, 5)    # Wednesday, Saturday
    SHORT_DOWS = (1, 6)   # Tuesday, Sunday

    def __init__(
        self,
        vol_hours: int = 168,
        target_vol: float = 0.50,
        size_cap: float = 2.0,
    ):
        self.vol_hours = vol_hours
        self.target_vol = target_vol
        self.size_cap = size_cap
        self._rets: deque = deque(maxlen=vol_hours)
        self._prev_close: Optional[float] = None
        self._pos: int = 0   # -1/0/+1

    @property
    def name(self) -> str:
        return (
            f"CalendarDOWTimer({self.EXEC_MARKET},L{self.LONG_DOWS},"
            f"S{self.SHORT_DOWS},tv{self.target_vol:.2f})"
        )

    def reset(self) -> None:
        self._rets = deque(maxlen=self.vol_hours)
        self._prev_close = None
        self._pos = 0

    @staticmethod
    def _weekday(ts: int) -> int:
        # Unix epoch day 0 (1970-01-01) was a Thursday = Python weekday 3.
        return (int(ts) // 86400 + 3) % 7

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

        ann_vol = self._ann_vol()
        if ann_vol is None or close <= 0:
            return Signal.HOLD

        dow = self._weekday(candle.ts)
        if dow in self.LONG_DOWS:
            target = 1
        elif dow in self.SHORT_DOWS:
            target = -1
        else:
            target = 0

        if target == self._pos:
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0

        if target != 0:
            frac = min(self.target_vol / ann_vol, self.size_cap)
            size = frac * ctx.account.equity / close
            if size > 0:
                ctx.market_order(
                    self.EXEC_MARKET, Side.LONG if target == 1 else Side.SHORT, size
                )
                self._pos = target
        return Signal.HOLD
