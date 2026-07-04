"""ETH 24h overreaction fade, pure timed hold.

Hour-to-day-scale ETH moves that sit far in the tail of their trailing
distribution are dominated by forced flow (liquidation chains, stop cascades,
levered perp chasers) rather than information. When the trailing 24h log
return exceeds z_threshold sigma of its trailing z-window distribution, fade
the move and hold exactly hold_hours. No early exit: cutting the hold when z
normalizes early forfeits most of the unwind drift (recorded BTC regularity,
tested here on ETH).
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthOverreactionFade(Strategy):
    """Fade |z|>thr 24h ETH moves vs trailing z-window distribution; hold N h."""

    MARKET = "ETH-PERP"

    def __init__(self, z_threshold: float = 2.5, hold_hours: int = 24,
                 z_window_hours: int = 720):
        self.z_threshold = z_threshold
        self.hold_hours = hold_hours
        self.z_window_hours = z_window_hours
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"EthOverreactionFade(z{self.z_threshold},hold{self.hold_hours}h,"
            f"w{self.z_window_hours}h)"
        )

    def reset(self) -> None:
        self._entry_ts = None

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts

        in_pos = any(p.market == self.MARKET for p in ctx.positions)
        if in_pos:
            if (
                self._entry_ts is not None
                and ts - self._entry_ts >= self.hold_hours * 3600
            ):
                ctx.close_position(self.MARKET)
                self._entry_ts = None
            return Signal.HOLD
        self._entry_ts = None

        need = self.z_window_hours + 25
        if len(history) + 1 < need:
            return Signal.HOLD
        closes = np.array(
            [c.close for c in history[-(need - 1):]] + [candle.close],
            dtype=float,
        )
        if not np.all(closes > 0):
            return Signal.HOLD
        logc = np.log(closes)
        r24 = logc[24:] - logc[:-24]
        current = r24[-1]
        base = r24[:-1]
        sd = float(np.std(base))
        if sd <= 0:
            return Signal.HOLD
        z = (current - float(np.mean(base))) / sd

        if abs(z) < self.z_threshold:
            return Signal.HOLD
        price = candle.close
        size = ctx.account.equity / price
        if size <= 0:
            return Signal.HOLD
        side = Side.LONG if z < 0 else Side.SHORT
        ctx.market_order(self.MARKET, side, size)
        self._entry_ts = ts
        return Signal.HOLD
