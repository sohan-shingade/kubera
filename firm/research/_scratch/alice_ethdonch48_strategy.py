"""ETH weekly Donchian breakout continuation, long/short, 48h timed hold.

A close beyond the trailing 168h channel extreme (current bar excluded)
signals staggered CTA inflow that capacity-bounded HLP market-making cannot
absorb; the move continues for ~48h. Long upper breaks, short lower breaks,
one position at a time, fixed timed exit.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthWeeklyDonchianBreakout(Strategy):
    """Break of trailing 168h close-extreme -> 48h timed hold, long/short."""

    def __init__(
        self,
        channel_hours: int = 168,
        hold_hours: int = 48,
        size_frac: float = 0.90,
    ):
        self.channel_hours = channel_hours
        self.hold_hours = hold_hours
        self.size_frac = size_frac
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"EthWeeklyDonchianBreakout(W{self.channel_hours}h,"
            f"H{self.hold_hours}h,s{self.size_frac:.2f})"
        )

    def reset(self) -> None:
        self._entry_ts = None

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # Timed exit: close any open position after hold_hours.
        if self._entry_ts is not None:
            if candle.ts - self._entry_ts >= self.hold_hours * 3600:
                for pos in list(ctx.positions):
                    ctx.close_position(pos.market)
                self._entry_ts = None
            else:
                return Signal.HOLD

        # history includes the current candle (engine appends before calling);
        # the channel uses the prior channel_hours bars, current bar excluded.
        if len(history) < self.channel_hours + 1:
            return Signal.HOLD

        window = history[-(self.channel_hours + 1) : -1]
        upper = max(c.close for c in window)
        lower = min(c.close for c in window)

        side: Optional[Side] = None
        if candle.close > upper:
            side = Side.LONG
        elif candle.close < lower:
            side = Side.SHORT
        if side is None:
            return Signal.HOLD

        equity = ctx.account.equity
        if equity <= 0 or candle.close <= 0:
            return Signal.HOLD
        size = self.size_frac * equity / candle.close
        ctx.market_order(candle.market, side, size)
        self._entry_ts = candle.ts
        return Signal.HOLD
