"""Alt de-leveraging bounce: long after a run of consecutive down-days, timed exit.

Mechanism: a cluster of consecutive daily declines on a mid-cap alt perp is a
forced-de-leveraging footprint (margin calls + trailing-stop liquidations of
levered longs cascading into thin Hyperliquid books). The forced taker selling
overshoots fair value; spot-DCA bid + HLP inventory rebalancing re-supply the
liquidity over the following ~few days, producing a transient bounce. We harvest
the short-lived liquidity-replenishment premium with a long-only, timed exit.

Daily logic, but the bridge feeds hourly candles by default, so we aggregate
hourly closes into completed UTC daily bars internally (so a reviewer re-running
at the default 3600s resolution reproduces the same decisions). All state is a
pure function of the candle stream -> deterministic / reproducible. This is the
LinkDeleverageBounce construction (approved sig_linkdlbounce) ported to a second
market as a cross-market replication test of the de-leveraging-overshoot edge.
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class AltDeleverageBounce(Strategy):
    """Long after K consecutive down-days, hold H days, then flat."""

    def __init__(self, k: int = 3, hold_days: int = 2):
        self.k = k
        self.hold_days = hold_days
        self.reset()

    @property
    def name(self) -> str:
        return f"AltDeleverageBounce(k={self.k}d,H={self.hold_days}d)"

    def reset(self) -> None:
        self.cur_day = None
        self.run_close = None
        self.daily_closes: List[float] = []
        self.hold = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        day = candle.ts // 86400

        if self.cur_day is None:
            self.cur_day = day
            self.run_close = candle.close
            return Signal.HOLD

        if day != self.cur_day:
            self.daily_closes.append(self.run_close)
            self.cur_day = day

            if self.hold > 0:
                self.hold -= 1

            if self.hold == 0:
                dc = self.daily_closes
                rl = 0
                i = len(dc) - 1
                while i > 0 and dc[i] < dc[i - 1]:
                    rl += 1
                    i -= 1
                if rl >= self.k:
                    self.hold = self.hold_days

        self.run_close = candle.close
        return Signal.BUY if self.hold > 0 else Signal.SELL
