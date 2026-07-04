"""BTC intrabar wick-rejection reversion.

Each bar's rejection wicks measure where aggressive takers were absorbed and
pushed back: a large UPPER wick (high pierced, close fell back) is sellers /
market-makers fading a momentum-taker spike into resistance; a large LOWER
wick (low pierced, close recovered) is buyers / spot-DCA absorbing a forced
liquidation flush. The friction: HL's taker-driven flow over-extends intrabar
into thin top-of-book, then HLP + passive resting liquidity re-prices it back.
We fade the rejected side and hold a short window for the snap-back, before
multi-bar trend continuation reasserts (BTC continues at the daily horizon but
reverts intrabar). Continuous: a smoothed wick-imbalance keeps capital deployed.
"""

from collections import deque
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcWickReversion(Strategy):
    """Fade rejected-wick side on BTC-PERP, smoothed, hysteresis, timed hold."""

    EXEC_MARKET = "BTC-PERP"

    def __init__(
        self,
        smooth: int = 6,        # bars to average the wick-imbalance over
        enter: float = 0.20,    # |smoothed imbalance| band to open
        exit: float = 0.05,     # band to flatten (hysteresis)
        min_hold_h: int = 6,    # min hours in a position
        gross_frac: float = 1.0,
    ):
        self.smooth = smooth
        self.enter = enter
        self.exit = exit
        self.min_hold_h = min_hold_h
        self.gross_frac = gross_frac
        self._imb: deque = deque()
        self._sum = 0.0
        self._pos = 0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcWickReversion(sm{self.smooth},en{self.enter:g},"
            f"ex{self.exit:g},h{self.min_hold_h})"
        )

    def reset(self) -> None:
        self._imb = deque()
        self._sum = 0.0
        self._pos = 0
        self._entry_ts = None

    @staticmethod
    def _bar_imbalance(c: Candle) -> float:
        rng = c.high - c.low
        if rng <= 0:
            return 0.0
        body_hi = c.close if c.close >= c.open else c.open
        body_lo = c.close if c.close < c.open else c.open
        upper = c.high - body_hi   # rejected up-move
        lower = body_lo - c.low    # rejected down-move
        # positive => lower wick dominant (down rejected) => fade => go LONG
        return (lower - upper) / rng

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        x = self._bar_imbalance(candle)
        self._imb.append(x)
        self._sum += x
        if len(self._imb) > self.smooth:
            self._sum -= self._imb.popleft()
        if len(self._imb) < self.smooth:
            return Signal.HOLD
        s = self._sum / self.smooth

        # target with hysteresis
        if self._pos == 0:
            tgt = 1 if s > self.enter else (-1 if s < -self.enter else 0)
        elif self._pos > 0:
            tgt = 0 if s < self.exit else 1
        else:
            tgt = 0 if s > -self.exit else -1

        ts = candle.ts
        if tgt == self._pos:
            return Signal.HOLD
        if (
            self._pos != 0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.min_hold_h * 3600
        ):
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
            self._entry_ts = None
        if tgt != 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    ctx.market_order(
                        self.EXEC_MARKET, Side.LONG if tgt > 0 else Side.SHORT, size
                    )
                    self._pos = tgt
                    self._entry_ts = ts
        return Signal.HOLD
