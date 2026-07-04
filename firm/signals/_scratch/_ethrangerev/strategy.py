"""ETH range-position reversion, gated by a low realized-vol regime.

In calm consolidation regimes ETH-PERP oscillates inside its trailing N-hour
high-low range. Passive flow (TWAP / portfolio rebalancers) and options-dealer
gamma hedging provide capacity-limited liquidity that pins price away from the
range extremes: a print at the lower extreme bounces, the upper extreme fades.
We BUY when range-position %B < lo, SELL when %B > hi, hold up to H hours or
until %B mean-reverts through 0.5, and we only act when realized vol over the
same window is below its own trailing median (the regime gate) — in high-vol /
trend regimes the range breaks and the same rule bleeds, so we stand aside.
Size is inverse-vol scaled so risk is constant across the calm regimes we trade.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthRangeRev(Strategy):
    """Fade trailing-range extremes on ETH-PERP only in low-vol regimes; timed exit."""

    EXEC_MARKET = "ETH-PERP"

    def __init__(
        self,
        N: int = 168,            # range + vol window (hours)
        H: int = 24,             # max hold (hours)
        lo: float = 0.15,        # %B entry: below -> long
        hi: float = 0.85,        # %B entry: above -> short
        target_vol: float = 0.40,  # annualized vol target for inverse-vol sizing
        vol_hist: int = 720,     # window over which we take the median vol for the gate
        gross_frac: float = 1.0,
    ):
        self.N = N
        self.H = H
        self.lo = lo
        self.hi = hi
        self.target_vol = target_vol
        self.vol_hist = vol_hist
        self.gross_frac = gross_frac
        self._closes: deque = deque()
        self._volhist: deque = deque()
        self._pos: int = 0            # -1 / 0 / +1
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"EthRangeRev(N{self.N}h,H{self.H}h,b{self.lo:g}/{self.hi:g},"
            f"tv{self.target_vol:g})"
        )

    def reset(self) -> None:
        self._closes = deque()
        self._volhist = deque()
        self._pos = 0
        self._entry_ts = None

    def _ann_vol(self, c: list) -> float:
        rs = [math.log(c[i] / c[i - 1]) for i in range(len(c) - self.N, len(c))]
        mu = sum(rs) / len(rs)
        var = sum((r - mu) ** 2 for r in rs) / len(rs)
        return (var ** 0.5) * (8760 ** 0.5)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        self._closes.append(candle.close)
        if len(self._closes) > self.N + 2:
            self._closes.popleft()
        if len(self._closes) < self.N + 1:
            return Signal.HOLD

        c = list(self._closes)
        window = c[-self.N:]
        hi_p = max(window)
        lo_p = min(window)
        rng = hi_p - lo_p
        if rng <= 0:
            return Signal.HOLD
        pb = (candle.close - lo_p) / rng         # range position in [0,1]

        ann_vol = self._ann_vol(c)
        self._volhist.append(ann_vol)
        if len(self._volhist) > self.vol_hist:
            self._volhist.popleft()

        ts = candle.ts
        price = candle.close
        if price <= 0:
            return Signal.HOLD

        # ---- exit logic first (timed OR mean-revert through midline) ----
        if self._pos != 0 and self._entry_ts is not None:
            held = ts - self._entry_ts
            reverted = (self._pos > 0 and pb >= 0.5) or (self._pos < 0 and pb <= 0.5)
            if held >= self.H * 3600 or reverted:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._entry_ts = None
            else:
                return Signal.HOLD  # stay in the trade

        # ---- regime gate: only enter when current vol below trailing median ----
        if len(self._volhist) < max(50, self.N):
            return Signal.HOLD
        med = sorted(self._volhist)[len(self._volhist) // 2]
        if ann_vol > med:
            return Signal.HOLD  # high-vol regime -> stand aside

        # inverse-vol size (constant risk across the calm regimes we trade)
        vscale = min(self.target_vol / ann_vol, 1.0) if ann_vol > 0 else 0.0
        size = vscale * self.gross_frac * ctx.account.equity / price
        if size <= 0:
            return Signal.HOLD

        if pb < self.lo:
            ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
            self._pos = 1
            self._entry_ts = ts
        elif pb > self.hi:
            ctx.market_order(self.EXEC_MARKET, Side.SHORT, size)
            self._pos = -1
            self._entry_ts = ts
        return Signal.HOLD
