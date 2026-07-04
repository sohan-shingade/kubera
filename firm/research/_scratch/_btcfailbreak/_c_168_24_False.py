"""BTC failed-breakout (false-break) reversal.

Fades ONLY breakouts that are rejected intrabar: price pokes past the trailing
N-hour Donchian extreme but the bar CLOSES back inside the channel. That close-
back-inside selection isolates the trapped-breakout-cohort (stop-hunt / liquidity
grab) whose forced unwind reverts price toward the channel interior over the next
H hours. Plain channel-fade is dead on BTC because breakouts that HOLD continue;
this strategy only trades the failed subset. State machine with a fixed H-hour
hold and a fresh-signal refresh, so deployment stays meaningful.
"""

from collections import deque
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcFailedBreakReversal(Strategy):
    """Fade intrabar-rejected Donchian breakouts on BTC-PERP."""

    EXEC_MARKET = "BTC-PERP"

    def __init__(
        self,
        n: int = 168,            # Donchian channel lookback (hours)
        hold: int = 24,         # hold horizon (hours)
        long_only: bool = False,  # if True, only fade failed-LOW breakdowns (long)
        gross_frac: float = 1.0,
    ):
        self.n = n
        self.hold = hold
        self.long_only = long_only
        self.gross_frac = gross_frac
        # rolling window of prior-bar highs/lows (EXCLUDING the current bar)
        self._highs: deque = deque()
        self._lows: deque = deque()
        self._pos: int = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return f"BtcFailedBreakReversal(N{self.n}h,H{self.hold}h,{leg})"

    def reset(self) -> None:
        self._highs = deque()
        self._lows = deque()
        self._pos = 0
        self._entry_ts = None

    def _signal(self, candle: Candle) -> int:
        """+1 long (failed low-break), -1 short (failed high-break), 0 none.

        Uses the channel formed by the N prior bars (current bar excluded).
        """
        if len(self._highs) < self.n:
            return 0
        ch_high = max(self._highs)
        ch_low = min(self._lows)
        sig = 0
        # failed UPSIDE breakout: poked above prior high, closed back inside -> short
        if candle.high > ch_high and candle.close < ch_high:
            sig = +1   # CONT
        # failed DOWNSIDE breakout: poked below prior low, closed back inside -> long
        elif candle.low < ch_low and candle.close > ch_low:
            sig = -1
        if self.long_only and sig < 0:
            sig = 0
        return sig

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            # still maintain the rolling channel for warmup consistency
            self._push(candle)
            return Signal.HOLD

        sig = self._signal(candle)
        ts = candle.ts

        # exit on hold expiry
        if self._pos != 0 and self._entry_ts is not None:
            if ts - self._entry_ts >= self.hold * 3600:
                ctx.close_position(self.EXEC_MARKET)
                self._pos = 0
                self._entry_ts = None

        # enter (or refresh on a fresh same-direction signal) when flat
        if sig != 0 and self._pos == 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    side = Side.LONG if sig > 0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = sig
                    self._entry_ts = ts

        self._push(candle)
        return Signal.HOLD

    def _push(self, candle: Candle) -> None:
        self._highs.append(candle.high)
        self._lows.append(candle.low)
        if len(self._highs) > self.n:
            self._highs.popleft()
            self._lows.popleft()
