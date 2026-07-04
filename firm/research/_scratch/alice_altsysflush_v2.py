"""Systemic alt-basket flush reversion.

When >= 7 of 8 liquid alt perps post negative 24h returns AND the equal-weight
basket 24h return is below -z x its trailing 30d std, the selloff is
flow-driven (cross-collateral liquidation cascade), not information-driven.
Long the equal-weight basket, timed exit after a fixed hold. Idiosyncratic
crashes (low breadth) are deliberately skipped — those continue on alts.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltSystemicFlushReversion(Strategy):
    """Long 8-alt equal-weight basket after breadth-confirmed systemic flush."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SUI-PERP",
        "XRP-PERP",
    ]

    RET_HOURS = 24          # horizon of the flush move
    VOL_WINDOW = 720        # trailing 30d of hourly-sampled basket 24h returns
    MIN_VOL_OBS = 600

    def __init__(
        self,
        z_threshold: float = 1.0,
        hold_hours: int = 48,
        min_breadth: int = 7,
        gross_frac: float = 0.95,
    ):
        self.z_threshold = z_threshold
        self.hold_hours = hold_hours
        self.min_breadth = min_breadth
        self.gross_frac = gross_frac
        self._basket_r24: deque = deque(maxlen=self.VOL_WINDOW)
        self._bars_held: int = 0
        self._in_trade: bool = False

    @property
    def name(self) -> str:
        return (
            f"AltSystemicFlushReversion(z{self.z_threshold:.1f},"
            f"h{self.hold_hours},b{self.min_breadth}/8)"
        )

    def reset(self) -> None:
        self._basket_r24 = deque(maxlen=self.VOL_WINDOW)
        self._bars_held = 0
        self._in_trade = False

    def _r24(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=self.RET_HOURS + 1)
        if not candles or len(candles) < self.RET_HOURS + 1:
            return None
        first = candles[-(self.RET_HOURS + 1)].close
        last = candles[-1].close
        if first <= 0:
            return None
        return last / first - 1.0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        rets = []
        for m in self.MARKETS:
            r = self._r24(ctx, m)
            if r is None:
                return Signal.HOLD
            rets.append(r)

        basket = sum(rets) / len(rets)
        self._basket_r24.append(basket)

        if self._in_trade:
            self._bars_held += 1
            if self._bars_held >= self.hold_hours:
                for m in self.MARKETS:
                    ctx.close_position(m)
                self._in_trade = False
                self._bars_held = 0
            return Signal.HOLD

        if len(self._basket_r24) < self.MIN_VOL_OBS:
            return Signal.HOLD

        n = len(self._basket_r24)
        mean = sum(self._basket_r24) / n
        var = sum((x - mean) ** 2 for x in self._basket_r24) / n
        std = math.sqrt(var)
        if std <= 0:
            return Signal.HOLD

        breadth = sum(1 for r in rets if r < 0)
        z = (basket - mean) / std

        if breadth >= self.min_breadth and z <= -self.z_threshold:
            equity = ctx.account.equity
            per_leg = equity * self.gross_frac / len(self.MARKETS)
            for m in self.MARKETS:
                candles = ctx.get_candles(m, lookback=1)
                px = candles[-1].close if candles else 0.0
                if px <= 0:
                    continue
                ctx.market_order(m, Side.LONG, per_leg / px)
            self._in_trade = True
            self._bars_held = 0

        return Signal.HOLD
