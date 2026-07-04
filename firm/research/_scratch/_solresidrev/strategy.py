"""Single-market funding-rate fade on AVAX-PERP (Hyperliquid).

When AVAX perpetual funding pushes to a trailing extreme, the crowded side of
the book is paying to hold its position. Extreme POSITIVE funding means levered
longs (momentum/retail chasing an AVAX move) are paying through the nose to the
short side; extreme NEGATIVE funding means crowded shorts are paying longs. The
desks that would neutralize that crowding — basis/market-making desks running a
delta-hedged perp inventory — are capacity-constrained in a single mid-cap alt:
AVAX spot borrow is lumpy and the hedge ties up balance sheet, so they do not
instantly arb the funding back to fair. The result is that funding extremes
predict a short-horizon REVERSAL of the recent move AND pay carry to the fading
side. We FADE: when trailing-z of hourly funding is high we go SHORT AVAX (we
receive funding from the crowded longs and ride the reversal); when it is deeply
negative we go LONG (receive funding from crowded shorts). Hysteresis on the
z-score keeps entries/exits deterministic and turnover bounded. This is a
positioning signal, not a directional-beta bet — it trades both sides — so it is
robust to whether the broad regime is bull or bear.
"""

from typing import List, Optional
import statistics

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxFundingFade(Strategy):
    """Fade trailing-z funding extremes on AVAX-PERP; receive carry on the fade."""

    MARKET = "AVAX-PERP"

    def __init__(
        self,
        z_window: int = 168,     # trailing window for funding z-score (~1 week)
        z_entry: float = 1.5,    # enter fade when |z| crosses this
        z_exit: float = 0.5,     # close when |z| falls back inside this (hysteresis)
        max_frac: float = 1.0,   # fraction of equity deployed per position
    ):
        self.z_window = z_window
        self.z_entry = z_entry
        self.z_exit = z_exit
        self.max_frac = max_frac
        self._pos = 0  # -1 short, 0 flat, +1 long

    @property
    def name(self) -> str:
        return (
            f"AvaxFundingFade(z{self.z_window}h,e{self.z_entry:.1f},"
            f"x{self.z_exit:.1f})"
        )

    def reset(self) -> None:
        self._pos = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        fr = ctx.get_funding_rates(self.MARKET, lookback=self.z_window + 2)
        if fr is None or len(fr) < self.z_window:
            return Signal.HOLD
        rates = [r for _, r in fr]
        win = rates[-self.z_window:]
        mu = statistics.mean(win)
        sd = statistics.pstdev(win)
        if sd <= 0:
            return Signal.HOLD
        z = (rates[-1] - mu) / sd

        # Decide target position from z with hysteresis.
        target = self._pos
        if self._pos == 0:
            if z > self.z_entry:
                target = -1
            elif z < -self.z_entry:
                target = 1
        elif self._pos == 1:
            if z > self.z_entry:        # flipped to crowded-long extreme
                target = -1
            elif z > -self.z_exit:      # reverted back inside band
                target = 0
        elif self._pos == -1:
            if z < -self.z_entry:       # flipped to crowded-short extreme
                target = 1
            elif z < self.z_exit:
                target = 0

        if target == self._pos:
            return Signal.HOLD

        eq = ctx.account.equity
        price = candle.close
        if eq <= 0 or price <= 0:
            return Signal.HOLD

        # Flatten any existing position first (clean flip / exit).
        if self._pos != 0:
            ctx.close_position(self.MARKET)
        self._pos = 0

        if target != 0:
            size = self.max_frac * eq / price
            if size > 0:
                side = Side.LONG if target > 0 else Side.SHORT
                ctx.market_order(self.MARKET, side, size)
                self._pos = target

        return Signal.HOLD
