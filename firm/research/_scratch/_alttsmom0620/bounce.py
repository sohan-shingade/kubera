from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class CapitulationBounce(Strategy):
    """Long a single alt perp after a sharp multi-day washout, timed exit."""

    def __init__(self, drop_hours: int = 48, drop_thr: float = -0.1,
                 hold_hours: int = 72, gross_frac: float = 1.0):
        self.drop_hours = drop_hours
        self.drop_thr = drop_thr
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (f"CapitulationBounce(d{self.drop_hours}h,"
                f"thr{self.drop_thr:.2f},h{self.hold_hours}h)")

    def reset(self) -> None:
        self._entry_ts = None

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None or len(history) < self.drop_hours + 1:
            return Signal.HOLD

        # In a position: hold until the timed exit.
        if self._entry_ts is not None:
            if candle.ts - self._entry_ts >= self.hold_hours * 3600:
                ctx.close_position(candle.market)
                self._entry_ts = None
            return Signal.HOLD

        # Flat: enter long on a fresh washout.
        past = history[-self.drop_hours - 1].close
        if past <= 0:
            return Signal.HOLD
        ret = candle.close / past - 1.0
        if ret < self.drop_thr:
            equity = ctx.account.equity
            notional = self.gross_frac * equity
            if candle.close > 0 and notional > 0:
                ctx.market_order(candle.market, Side.LONG, notional / candle.close)
                self._entry_ts = candle.ts
        return Signal.HOLD
