"""ETH-PERP Donchian channel breakout — always-in trend follower.

Hypothesis: ETH-PERP medium-horizon Donchian channel breakouts persist as
trend. Go long when the current close prints above the highest high of the
prior N hours; go short when it prints below the prior-N-hour lowest low.
Flip on the opposite break and stay in the market — the strategy is always
either long or short once warmed up, so it earns the trend premium on both
sides rather than sitting flat.

Mechanism / participants: a channel break is the point where the prior
price balance fails and one-sided flow dominates. Slow institutional/ETF/
treasury accumulation plus CTA trend participation push ETH in persistent
runs; the arb capital that would fade a break is capacity-limited (trend
followers crowd only at extremes) and retail under-reacts to regime shifts in
a 24/7 thin perp, so the post-break drift continues past the break bar. This
is the classic trend premium, expressed as a price-extreme breakout rather
than a return-sign TSMOM.

Why it persists: behavioral under-reaction + capacity (trend followers cannot
size infinitely) + informational (slow diffusion of macro flows into a thin
perp). The medium-horizon trend premium in liquid majors has survived decades
of publication.

Single-market ETH-PERP, symmetric long/short via ctx.market_order. No funding
signal. Donchian channel is computed from history[:-1] (the bridge's history
INCLUDES the current candle, so the prior-N channel must exclude it to avoid
look-ahead).
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthDonchianBreakout(Strategy):
    """Always-in ETH Donchian channel breakout; flip long/short on N-hour break."""

    def __init__(self, channel: int = 168, capital_frac: float = 0.5):
        self.channel = channel
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return f"EthDonchianBreakout(N{self.channel}h,cf{self.capital_frac})"

    def reset(self) -> None:
        self._side = 0  # -1 short, 0 flat, +1 long

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # history includes the current candle -> exclude it for the prior channel.
        if len(history) < self.channel + 1:
            return Signal.HOLD
        prior = history[:-1]
        window = prior[-self.channel:]
        upper = max(c.high for c in window)
        lower = min(c.low for c in window)

        px = candle.close
        target = self._side
        if px > upper:
            target = 1
        elif px < lower:
            target = -1
        # inside the channel: hold whatever side we already carry (always-in)

        if target == self._side:
            return Signal.HOLD

        # Flip: close any existing position, open the new side.
        if self._side != 0:
            ctx.close_position(candle.market)
        size = (ctx.account.cash * self.capital_frac) / px
        if size <= 0:
            self._side = 0
            return Signal.HOLD
        side = Side.LONG if target == 1 else Side.SHORT
        ctx.market_order(candle.market, side, size)
        self._side = target
        return Signal.HOLD
