"""Weekly calendar L/S on XRP-PERP — fixed clock rule.

Cross-market replication of the firm's funding-neutral weekly seasonality rule:
long Fri+Sat, short Thu+Sun, flat Mon-Wed. The drift is operational, not
informational — driven by the weekly options-expiry (Deribit/CEX settle Fri
08:00 UTC) plus the weekend-liquidity/desk-staffing cycle. Into Thursday expiry
short-gamma dealers de-risk and mandate desks de-gross, pressuring spot; the
Friday clamp-release and pre-weekend short-covering bid price up Fri+Sat; weekend
order-book thinness and Monday-gap anticipation drag Sunday. XRP adds a
retail/Asia-heavy weekend flow tilt (payments narrative, distinct participant
base) on top of the shared settlement clock. Flow recurs on the settlement/
staffing clock, not the perp price, and a marginal arb must warehouse weekend
risk to flatten it — so it is capacity-limited and persists.

Funding-neutral by construction (2 long + 2 short days/week), which is why it
survives on alts where directional-long strategies are killed by the funding tax.
Deterministic and rank-free -> fills reproduce bar-for-bar on the bridge.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class XrpWeeklyCalendar(Strategy):
    """Long {Fri,Sat}, short {Thu,Sun}, flat {Mon,Tue,Wed}. Daily 00:00 UTC rebalance."""

    EXEC_MARKET = "XRP-PERP"

    LONG_DAYS = frozenset({4, 5})   # Fri, Sat (Mon=0)
    SHORT_DAYS = frozenset({3, 6})  # Thu, Sun

    def __init__(self, entry_hour: int = 12, gross_frac: float = 0.25):
        self.entry_hour = entry_hour
        self.gross_frac = gross_frac
        self._pos: int = 0

    @property
    def name(self) -> str:
        return (
            f"XrpWeeklyCalendar(L=Fri,Sat;S=Thu,Sun;@{self.entry_hour:02d}UTC,"
            f"gf{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._pos = 0

    @staticmethod
    def _weekday(ts: int) -> int:
        return (ts // 86400 + 3) % 7  # 1970-01-01 = Thursday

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
        if self._hour(ts) != self.entry_hour:
            return Signal.HOLD

        desired = self._desired(ts)
        if desired == self._pos:
            return Signal.HOLD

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
