"""AVAX-PERP two-sided volatility-targeted Donchian channel-breakout continuation.

AVAX-PERP (Avalanche) is a high-beta single mid-cap L1 perp whose marginal
price-setter on a fresh breakout is attention/momentum retail — CT narrative
waves, trend-followers, L1-rotation flow — that adds to a move over days rather
than in one efficient jump. When price closes through its trailing two-week
high (or low), that cohort piles in and the move under-reacts relative to its
eventual level. The desk that would fade the overshoot is capacity-constrained
PER NAME: AVAX has limited cheap borrowable spot float (a large staked / locked
supply and lumpy large holders), so shorting a breakout means sourcing scarce,
costly borrow AND paying persistently wide perp funding to carry the short while
the trend runs; inventory risk on a single thin mid-cap is high. That limit-to-
arbitrage lets a confirmed channel break persist for ~2-3 days before it is
absorbed. The per-name capacity is too small for the large basis desks to bother
arbing it away, which is why it survives.

We trade it two-sided (long up-breaks, short down-breaks) so this is NOT
AVAX-long beta. On each 8h decision we set the SIGN from the trailing-channel
breakout (close above trailing N-high -> +1, below trailing N-low -> -1, else
hold the prior sign: always-in continuation once triggered), and size that sign
by inverse realized volatility to a constant daily risk target. Vol-targeting is
load-bearing: it holds risk constant and de-levers into AVAX's violent vol
spikes, keeping drawdown inside the 20% circuit-breaker rail where a raw +/- sign
breakout would blow through it. Deployment ~99% once the channel is first taken;
turnover stays low because a confirmed break rarely flips inside the hold.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxDonchianBreakoutVT(Strategy):
    """AVAX-PERP trailing-channel breakout, two-sided, sized to constant risk."""

    EXEC_MARKET = "AVAX-PERP"

    def __init__(
        self,
        channel_h: int = 336,             # trailing Donchian channel lookback (~2 weeks)
        vol_window_h: int = 336,          # realized-vol lookback
        rebalance_h: int = 8,             # decide every 8h
        target_daily_vol: float = 0.006,  # constant daily risk target (keeps dd inside 20% rail)
        max_frac: float = 1.0,            # leverage cap (fraction of equity)
    ):
        self.channel_h = channel_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._cur_frac: float = 0.0
        self._sign: float = 0.0           # last breakout sign (continuation state)
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"AvaxDonchianBreakoutVT(ch{self.channel_h}h,rb{self.rebalance_h}h,"
            f"tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._cur_frac = 0.0
        self._sign = 0.0
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1

        need = max(self.channel_h, self.vol_window_h) + 2
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD

        # Build a causal close series whose last element is the current bar,
        # robust to whether the engine already appended `candle` to history.
        closes = [c.close for c in history]
        if not closes or closes[-1] != candle.close:
            closes.append(candle.close)
        px_now = closes[-1]
        if px_now <= 0:
            return Signal.HOLD

        # Trailing channel EXCLUDES the current bar (history[:-1]); no look-ahead.
        window = closes[-(self.channel_h + 1):-1]
        if len(window) < self.channel_h:
            return Signal.HOLD
        hi = max(window)
        lo = min(window)

        # Breakout sets/refreshes the sign; otherwise hold prior sign (continuation).
        if px_now > hi:
            self._sign = 1.0
        elif px_now < lo:
            self._sign = -1.0
        if self._sign == 0.0:
            return Signal.HOLD

        # realized vol of last vol_window_h hourly log returns (causal)
        rets = []
        sub = closes[-(self.vol_window_h + 1):]
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD

        raw = self._sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        target = max(-self.max_frac, min(self.max_frac, raw))

        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac
        eq = ctx.account.equity
        if eq <= 0:
            return
        # Direction flip (or moving through flat): flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.EXEC_MARKET)
            self._cur_frac = 0.0
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._cur_frac = target
