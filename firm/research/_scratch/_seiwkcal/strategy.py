"""SEI weekly seasonality — fixed calendar long/short.

SEI-PERP carries the same recurring intra-week drift the firm has already booked
on DOGE/BTC/ETH/SOL: a pre-weekend bid on Friday and Saturday and a pre-/post-
weekend fade on Thursday and Sunday. The driver is the weekly options-expiry +
weekend-liquidity cycle, not a price signal. Major-CEX/Deribit weeklies expire
Friday 08:00 UTC; into Thursday expiry dealers run short gamma and de-risk,
pressuring spot; once the expiry clamp releases, pre-weekend short-covering bids
price up through Friday and Saturday. Weekend order-book thinness plus Monday-
gap-down anticipation drags Sunday. The friction is operational — settlement and
desk hedging run on the clock, so the flow recurs on the calendar rather than
being arbitraged into the prior session. A marginal arb cannot warehouse weekend
inventory in a thin alt like SEI at size, so the premium persists (capacity-
limited), and is strongest in the lower-liquidity alt names where weekend depth
is thinnest.

The rule is a fixed weekly clock: long Fri+Sat, short Thu+Sun, flat Mon-Wed.
This is the firm's pre-registered weekend-bid/midweek-fade rule ported to a fresh
market cell (SEI) — no per-market day fishing. The L/S structure is roughly
beta-neutral over the week, so most of the PnL is SEI-idiosyncratic weekend flow
rather than market beta, keeping correlation to the existing DOGE calendar cell
low. Position is set once per day at 00:00 UTC and held 24h; the rule is
deterministic and rank-free, so fills reproduce bar-for-bar on the bridge.
gross_frac is sized to hold the worst-case drawdown near the firm's ~20% rail.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SeiWeeklyCalendar(Strategy):
    """Long SEI-PERP Fri+Sat, short Thu+Sun, flat Mon-Wed. Daily 00:00 UTC rebalance."""

    EXEC_MARKET = "SEI-PERP"

    # weekday: Mon=0 ... Sun=6
    LONG_DAYS = frozenset({4, 5})   # Fri, Sat
    SHORT_DAYS = frozenset({3, 6})  # Thu, Sun

    def __init__(self, entry_hour: int = 0, gross_frac: float = 0.20):
        self.entry_hour = entry_hour
        self.gross_frac = gross_frac  # sized to the ~20% max-drawdown rail
        self._pos: int = 0  # -1 short, 0 flat, +1 long

    @property
    def name(self) -> str:
        return (
            f"SeiWeeklyCalendar(L=Fri,Sat;S=Thu,Sun;@{self.entry_hour:02d}UTC,"
            f"gf{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._pos = 0

    @staticmethod
    def _weekday(ts: int) -> int:
        # 1970-01-01 was a Thursday (Mon=0 -> Thu=3).
        return (ts // 86400 + 3) % 7

    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24

    def _desired(self, ts: int) -> int:
        wd = self._weekday(ts)
        if wd in self.LONG_DAYS:
            return 1
        if wd in self.SHORT_DAYS:
            return -1
        return 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts

        # Rebalance once per day at the entry hour.
        if self._hour(ts) != self.entry_hour:
            return Signal.HOLD

        desired = self._desired(ts)
        if desired == self._pos:
            return Signal.HOLD

        # Flatten any existing position, then open the new one.
        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0

        if desired != 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    side = Side.LONG if desired > 0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = desired

        return Signal.HOLD
