"""BTC controlled-drawdown dip-buy within a structural uptrend.

Mechanism: inside a confirmed uptrend (trailing weekly momentum > 0), forced
de-leveraging events (margin calls, stop runs, liquidation engines on
Hyperliquid clearing levered-long inventory) drive price into a moderate
drawdown from its trailing 30d high. Patient liquidity providers (basis desks,
spot-buyers rebalancing back to target weight) re-absorb the supply and price
recovers toward the prior high. We enter long when the drawdown from the
trailing high crosses a threshold, and exit on recovery (price back within a
small band of the trailing high) or a max hold. Long-only: in an uptrend the
short leg fights the structural drift and is funding-taxed.

Distinct from BtcSemivarRegime (variance-share trigger), funding-fade (funding
trigger) and single-bar z-overreaction (the trigger is a *path* drawdown from a
trailing high, gated by trend). High deployment: positions held through the
recovery, reversing every cycle.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcDipBuyUptrend(Strategy):
    """Buy moderate drawdowns from the trailing high while the weekly trend is up."""

    EXEC_MARKET = "BTC-PERP"
    MAX_HOLD_HOURS = 240

    def __init__(
        self,
        high_window: int = 720,    # trailing hours for the reference high
        dip: float = 0.10,         # enter long when price <= (1-dip) * trailing high
        recover: float = 0.02,     # exit when price >= (1-recover) * trailing high
        trend_window: int = 168,   # weekly momentum gate; 0 disables the gate
        gross_frac: float = 1.0,
    ):
        self.high_window = high_window
        self.dip = dip
        self.recover = recover
        self.trend_window = trend_window
        self.gross_frac = gross_frac
        self._highs: deque = deque()      # trailing closes for the high window
        self._trend: deque = deque()      # trailing closes for the trend gate
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcDipBuyUptrend(H{self.high_window}h,d{self.dip:g},"
            f"r{self.recover:g},tw{self.trend_window}h)"
        )

    def reset(self) -> None:
        self._highs = deque()
        self._trend = deque()
        self._pos = 0
        self._entry_ts = None

    def _uptrend(self, close: float) -> bool:
        if self.trend_window <= 0:
            return True
        self._trend.append(close)
        if len(self._trend) > self.trend_window + 1:
            self._trend.popleft()
        if len(self._trend) <= self.trend_window:
            return False
        return close > self._trend[0]

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        close = candle.close
        if close <= 0:
            return Signal.HOLD

        up = self._uptrend(close)

        self._highs.append(close)
        if len(self._highs) > self.high_window:
            self._highs.popleft()
        if len(self._highs) < self.high_window:
            return Signal.HOLD
        ref_high = max(self._highs)
        if ref_high <= 0:
            return Signal.HOLD
        drawdown = 1.0 - close / ref_high
        ts = candle.ts

        # exit logic
        if self._pos > 0:
            recovered = close >= (1.0 - self.recover) * ref_high
            timed_out = (
                self._entry_ts is not None
                and ts - self._entry_ts >= self.MAX_HOLD_HOURS * 3600
            )
            if recovered or timed_out:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._entry_ts = None
            return Signal.HOLD

        # entry logic
        if up and drawdown >= self.dip:
            price = close
            size = self.gross_frac * ctx.account.equity / price
            if size > 0:
                ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                self._pos = 1
                self._entry_ts = ts
        return Signal.HOLD
