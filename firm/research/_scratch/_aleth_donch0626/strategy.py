"""ETH weekly-channel (Donchian) breakout, vol-targeted, stop-and-reverse.

ETH-PERP trends at the multi-day horizon because the marginal price-setter on
breakouts is slow institutional/treasury flow (ETF creation baskets, staking-yield
allocators, DAT treasuries) that accumulates a directional position over days once
a new range high/low confirms — not in one efficient jump. The desk that would
fade the breakout is capacity-constrained: shorting a confirmed ETH uptrend means
paying persistently positive perp funding while the trend-followers and passive
inflows keep bidding, so the breakout under-reacts and the move extends. We enter
on a confirmed 168h (one-week) channel break (close above the prior-week high =
long, below prior-week low = short), exclude the current candle from the channel
to avoid look-ahead, and stay positioned stop-and-reverse so the book is deployed
~continuously through the trend. Size is inverse-realized-vol to a constant daily
risk target, which de-levers into ETH vol spikes and keeps drawdown bounded while
clearing the rf hurdle. Single market, price-only (uses the on_candle `history`
argument, not ctx.get_candles, which is empty on the single-market bridge path).
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthWeeklyChannelBreakout(Strategy):
    """168h Donchian stop-and-reverse on ETH-PERP, inverse-vol sized."""

    MARKET = "ETH-PERP"

    def __init__(
        self,
        channel_h: int = 168,         # one-week breakout channel
        vol_window_h: int = 168,      # realized-vol lookback for sizing
        rebalance_h: int = 4,         # re-check / resize every 4h
        target_daily_vol: float = 0.012,
        max_frac: float = 1.0,        # leverage cap
        deadband: float = 0.07,       # skip resize if target frac moves < this
    ):
        self.channel_h = channel_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._dir = 0          # -1 short, 0 flat, +1 long (last confirmed breakout)
        self._cur = 0.0        # signed fraction of equity currently held
        self._i = 0

    @property
    def name(self) -> str:
        return (
            f"EthWeeklyChannelBreakout(c{self.channel_h}h,rb{self.rebalance_h}h,"
            f"tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._dir = 0
        self._cur = 0.0
        self._i = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1

        need = max(self.channel_h, self.vol_window_h) + 2
        if len(history) < need:
            return Signal.HOLD

        # history[-1] IS the current candle (Flint convention) -> exclude it from the channel.
        window = history[-(self.channel_h + 1):-1]
        upper = max(c.high for c in window)
        lower = min(c.low for c in window)
        px = candle.close

        # Update direction on a confirmed close beyond the prior-week extreme (stop-and-reverse).
        if px > upper:
            self._dir = 1
        elif px < lower:
            self._dir = -1

        if i % self.rebalance_h != 0:
            return Signal.HOLD
        if self._dir == 0:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        # inverse-vol sizing
        closes = [c.close for c in history[-(self.vol_window_h + 1):]]
        rets = [math.log(b / a) for a, b in zip(closes[:-1], closes[1:]) if a > 0 and b > 0]
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD
        frac = self.target_daily_vol / (vol * math.sqrt(24.0))
        target = self._dir * max(-self.max_frac, min(self.max_frac, frac))

        self._rebalance(target, eq, px, ctx)
        return Signal.HOLD

    def _rebalance(self, target, equity, price, ctx):
        if price <= 0:
            return
        cur = self._cur
        if abs(target - cur) < self.deadband:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.MARKET)
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur = target
            return
        size = abs(delta) * equity / price
        if size <= 0:
            self._cur = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.MARKET, side, size)
        self._cur = target
