"""Single-name daily vol-scaled Donchian breakout-continuation (alt perp).

A close that prints a new N-day high (low) is information: it means the prior
multi-week supply (demand) shelf has been cleared. The marginal seller into that
shelf — overhang from unlock recipients, market-makers leaning against the range,
and take-profit limit ladders — is exhausted, so the next cohort of trend-followers
and systematic CTAs must lift offers (hit bids) at progressively worse prices to
build their position. That impact-driven continuation persists for days because the
slow money rebuilds the cleared shelf only gradually. We go long on a new H-day high,
short on a new H-day low, hold a fixed number of days, and size each position inverse
to trailing realized vol so risk is constant across calm and violent regimes. Daily
bars keep turnover low (a few flips a month); vol-scaling de-levers into blow-offs.
"""
from typing import List, Optional
import math
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltVolScaledBreakout(Strategy):
    """N-day Donchian breakout-continuation, inverse-vol sized, single alt perp."""

    def __init__(self, market: str = "PYTH-PERP", channel_d: int = 168, hold_d: int = 48,
                 vol_window_d: int = 336, target_daily_vol: float = 0.012, max_frac: float = 1.0):
        self.market = market
        self.channel_d = channel_d
        self.hold_d = hold_d
        self.vol_window_d = vol_window_d
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._cur = 0.0          # signed fraction held
        self._held = 0           # bars since entry
        self._i = 0

    @property
    def name(self) -> str:
        return (f"AltVolScaledBreakout({self.market.split('-')[0]},"
                f"ch{self.channel_d}d,h{self.hold_d}d,rv{self.vol_window_d}d)")

    EXEC_MARKET = property(lambda self: self.market)

    def reset(self) -> None:
        self._cur = 0.0; self._held = 0; self._i = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        self._i += 1
        need = max(self.channel_d, self.vol_window_d) + 2
        if len(history) < need:
            return Signal.HOLD
        # history[-1] IS the current bar already (Flint appends it before the call);
        # do NOT append candle again. Channel = channel_d COMPLETED bars before now.
        closes = [c.close for c in history]
        prior = closes[-(self.channel_d + 1):-1]      # last channel_d completed bars
        hi = max(prior); lo = min(prior)
        px = closes[-1]
        if px <= 0:
            return Signal.HOLD
        # realized vol (daily log-ret) over vol_window_d
        rets = [math.log(b / a) for a, b in zip(closes[-(self.vol_window_d + 1):-1], closes[-self.vol_window_d:]) if a > 0 and b > 0]
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = math.sqrt(sum((x - m) ** 2 for x in rets) / len(rets))
        if vol <= 0:
            return Signal.HOLD
        w = min(self.max_frac, self.target_daily_vol / vol)

        sig = 0
        if px > hi:
            sig = 1
        elif px < lo:
            sig = -1

        # entry / re-arm on fresh breakout
        if sig != 0 and sig != (1 if self._cur > 0 else -1 if self._cur < 0 else 0):
            self._rebalance(sig * w, px, ctx); self._held = 0
            return Signal.HOLD
        # holding
        if self._cur != 0:
            self._held += 1
            if self._held >= self.hold_d:
                self._rebalance(0.0, px, ctx); self._held = 0
        return Signal.HOLD

    def _rebalance(self, target: float, price: float, ctx) -> None:
        cur = self._cur
        eq = ctx.account.equity
        if eq <= 0 or price <= 0:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.market)
            self._cur = 0.0; cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        ctx.market_order(self.market, Side.LONG if delta > 0 else Side.SHORT, size)
        self._cur = target
