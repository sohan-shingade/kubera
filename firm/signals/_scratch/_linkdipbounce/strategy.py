"""LINK de-leveraging bounce: long after a run of consecutive down-days, short hold.

Mechanism: a cluster of consecutive daily declines on a mid-cap alt perp is a
forced-de-leveraging footprint (margin calls + trailing-stop liquidations of
levered longs cascading into thin Hyperliquid books). The forced taker selling
overshoots fair value; spot-DCA bid + HLP inventory rebalancing re-supply the
liquidity over the following ~3 days, producing a transient bounce. We harvest
the short-lived liquidity-replenishment premium with a long-only, timed exit.

Daily logic, but the bridge feeds hourly candles by default, so we aggregate
hourly closes into completed UTC daily bars internally (so a reviewer re-running
at the default 3600s resolution reproduces the same decisions). All state is a
pure function of the candle stream -> deterministic / reproducible.
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class LinkDeleverageBounce(Strategy):
    """Long LINK after K consecutive down-days, hold H days, then flat."""

    def __init__(self, k: int = 3, hold_days: int = 2):
        self.k = k
        self.hold_days = hold_days
        self.reset()

    @property
    def name(self) -> str:
        return f"LinkDeleverageBounce(k={self.k}d,H={self.hold_days}d)"

    def reset(self) -> None:
        self.cur_day = None          # UTC day index of the candle currently being built
        self.run_close = None        # running close of the in-progress day
        self.daily_closes: List[float] = []  # completed daily closes
        self.hold = 0                # days remaining committed long

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        day = candle.ts // 86400

        if self.cur_day is None:
            self.cur_day = day
            self.run_close = candle.close
            return Signal.HOLD

        if day != self.cur_day:
            # Previous UTC day just completed; finalize its close.
            self.daily_closes.append(self.run_close)
            self.cur_day = day

            if self.hold > 0:
                self.hold -= 1

            # Only evaluate a fresh entry when not currently committed.
            if self.hold == 0:
                dc = self.daily_closes
                rl = 0
                i = len(dc) - 1
                while i > 0 and dc[i] < dc[i - 1]:
                    rl += 1
                    i -= 1
                if rl >= self.k:
                    self.hold = self.hold_days

        # Track the running close of the in-progress day.
        self.run_close = candle.close

        # Stay long while committed; otherwise flat. The v1 adapter enters only
        # when flat (BUY) and exits only when long (SELL); repeats are no-ops.
        return Signal.BUY if self.hold > 0 else Signal.SELL
