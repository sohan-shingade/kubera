"""BTC funding-volatility regime long.

Long BTC-PERP only when the trailing W-hour std of hourly Hyperliquid funding
is below the p-quantile of its own trailing 90d distribution (stable-funding =
balanced positioning = structural drift regime); flat when funding churns
(leverage-flush regimes, where the levered crowd pays the liquidation toll).
"""

import math
from collections import deque
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side

MARKET = "BTC-PERP"


class BtcFundingVolRegimeLong(Strategy):
    """Long BTC iff vol-of-funding is in the calm tail of its 90d history."""

    QUANTILE_WINDOW = 2160   # 90d of hourly std observations
    MIN_QUANTILE_OBS = 1800

    def __init__(
        self,
        fund_window: int = 168,
        quantile_p: float = 0.50,
        gross_frac: float = 0.95,
    ):
        self.fund_window = fund_window
        self.quantile_p = quantile_p
        self.gross_frac = gross_frac
        self._std_hist: deque = deque(maxlen=self.QUANTILE_WINDOW)
        self._is_long: bool = False

    @property
    def name(self) -> str:
        return (
            f"BtcFundingVolRegimeLong(w{self.fund_window}h,"
            f"p{self.quantile_p:.2f})"
        )

    def reset(self) -> None:
        self._std_hist = deque(maxlen=self.QUANTILE_WINDOW)
        self._is_long = False

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        rates = ctx.get_funding_rates(MARKET, lookback=self.fund_window)
        if not rates or len(rates) < self.fund_window:
            return Signal.HOLD
        vals = [r[1] for r in rates[-self.fund_window:]]
        n = len(vals)
        mean = sum(vals) / n
        var = sum((x - mean) ** 2 for x in vals) / n
        std = math.sqrt(var)

        self._std_hist.append(std)
        if len(self._std_hist) < self.MIN_QUANTILE_OBS:
            return Signal.HOLD

        ordered = sorted(self._std_hist)
        idx = int(self.quantile_p * (len(ordered) - 1))
        threshold = ordered[idx]

        calm = std < threshold

        if calm and not self._is_long:
            px = candle.close
            if px <= 0:
                return Signal.HOLD
            size = ctx.account.equity * self.gross_frac / px
            ctx.market_order(MARKET, Side.LONG, size)
            self._is_long = True
        elif not calm and self._is_long:
            ctx.close_position(MARKET)
            self._is_long = False

        return Signal.HOLD
