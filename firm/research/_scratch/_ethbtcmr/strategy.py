"""ETH/BTC relative-value mean reversion, executed outright on ETH-PERP.

ETH and BTC co-move with a slowly-drifting log price ratio. Short-horizon
dislocations of that ratio away from its trailing mean are pushed by
single-leg flow (an ETH-specific ETF headline, a BTC-dominance rotation)
that basis/relative-value desks (Wintermute, Galaxy) are slow to fully
arbitrage because the two-leg perp carry costs margin. When ETH is rich
vs BTC (ratio z-score high) we short ETH; when ETH is cheap we go long;
we exit back to flat when the ratio normalizes. Direction is the RATIO
signal, not ETH's own momentum, so the edge is orthogonal to the trend /
funding / capitulation families already in the book. Execution is a single
outright ETH-PERP position (the BTC leg is a *signal*, not a traded leg),
which keeps fills deterministic and the strategy reproducible.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthBtcRatioReversion(Strategy):
    """Fade the ETH/BTC log-ratio z-score; trade ETH-PERP outright; hysteresis exit."""

    EXEC_MARKET = "ETH-PERP"
    REF_MARKET = "BTC-PERP"

    def __init__(
        self,
        W: int = 336,            # ratio mean/std window (hours)
        z_enter: float = 2.0,    # |z| to open
        z_exit: float = 0.5,     # |z| to flatten
        min_hold: int = 24,      # hours
        gross_frac: float = 1.0,
    ):
        self.W = W
        self.z_enter = z_enter
        self.z_exit = z_exit
        self.min_hold = min_hold
        self.gross_frac = gross_frac
        self._state = 0          # -1 short, 0 flat, +1 long
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"EthBtcRatioReversion(W{self.W}h,ze{self.z_enter:g},"
            f"zx{self.z_exit:g},mh{self.min_hold}h)"
        )

    def reset(self) -> None:
        self._state = 0
        self._entry_ts = None

    def _ratio_z(self, ctx) -> Optional[float]:
        need = self.W + 2
        eth = ctx.get_candles(self.EXEC_MARKET, lookback=need)
        btc = ctx.get_candles(self.REF_MARKET, lookback=need)
        if eth is None or btc is None:
            return None
        if len(eth) < self.W + 1 or len(btc) < self.W + 1:
            return None
        # align tail by index on shared length
        m = min(len(eth), len(btc))
        eth = eth[-m:]
        btc = btc[-m:]
        lr = [math.log(eth[i].close / btc[i].close) for i in range(m)
              if eth[i].close > 0 and btc[i].close > 0]
        if len(lr) < self.W + 1:
            return None
        window = lr[-(self.W + 1):-1]   # trailing W, excluding current
        n = len(window)
        mu = sum(window) / n
        var = sum((x - mu) ** 2 for x in window) / n
        sd = var ** 0.5
        if sd <= 0:
            return None
        return (lr[-1] - mu) / sd

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        z = self._ratio_z(ctx)
        if z is None:
            return Signal.HOLD
        ts = candle.ts

        # --- decide target state with hysteresis + min-hold ---
        target = self._state
        if self._state == 0:
            if z > self.z_enter:
                target = -1            # ETH rich -> short
            elif z < -self.z_enter:
                target = 1             # ETH cheap -> long
        else:
            held_ok = (self._entry_ts is None
                       or ts - self._entry_ts >= self.min_hold * 3600)
            if abs(z) < self.z_exit and held_ok:
                target = 0

        if target == self._state:
            return Signal.HOLD

        price = candle.close
        if price <= 0:
            return Signal.HOLD

        # flatten existing
        if self._state != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._state = 0
            self._entry_ts = None

        # open new
        if target != 0:
            size = self.gross_frac * ctx.account.equity / price
            if size > 0:
                side = Side.LONG if target > 0 else Side.SHORT
                ctx.market_order(self.EXEC_MARKET, side, size)
                self._state = target
                self._entry_ts = ts
        return Signal.HOLD
