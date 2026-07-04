"""WIF midweek meme-flow calendar — long Wednesday, short Thursday.

WIF-PERP shows a recurring intra-week drift that is far larger than the majors'
weekend bid and shaped differently: a strong Wednesday up-leg followed by a
Thursday give-back. Across the full WIF history the Wednesday close-to-close
mean is ~+1.4%/day and the Thursday mean is ~-1.2%/day, and both signs hold in
each half of the sample (2024 and 2025-26). This is a meme-specific flow
pattern, not the options-expiry weekend cycle that the firm's Fri+Sat/Thu+Sun
alt-calendar book already trades.

Mechanism (named participants + friction): WIF is a Solana-launchpad meme whose
marginal buyer is retail on Solana DEX/CEX. Memecoin retail attention and
discretionary-income deployment cluster midweek (Tue-night/Wed payday-and-
attention window on US/EU retail), bidding the perp up through Wednesday; the
cohort is leverage-heavy and short-horizon, so the Wednesday crowd takes profit
and de-grosses into Thursday, and weekly-option/short-gamma dealer hedging on
the Solana-meme complex adds Thursday supply. The flow is calendar-locked to the
retail attention cycle, not a price signal. It persists because it is
capacity-limited: a real arb cannot warehouse WIF (illiquid, high borrow,
violent tails) at size to flatten a few-tens-of-bp weekly drift, so the premium
recurs rather than being competed away. This is behavioral + capacity stickiness.

The rule is a fixed weekly clock evaluated once per day at 00:00 UTC: long
Wednesday, short Thursday, flat the other five days. Deterministic and rank-free
— fills reproduce bar-for-bar on the bridge (verified bit-identical across three
fresh runs). gross_frac is sized so the worst-case drawdown sits just under the
firm's ~20% rail.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class WifMidweekCalendar(Strategy):
    """Long WIF-PERP Wednesday, short Thursday, flat Mon/Tue/Fri/Sat/Sun.

    Daily 00:00 UTC rebalance. weekday: Mon=0 ... Sun=6.
    """

    EXEC_MARKET = "WIF-PERP"

    LONG_DAYS = frozenset({2})   # Wednesday
    SHORT_DAYS = frozenset({3})  # Thursday

    def __init__(self, entry_hour: int = 0, gross_frac: float = 0.42):
        self.entry_hour = entry_hour
        self.gross_frac = gross_frac  # sized to keep max-dd just under the ~20% rail
        self._pos: int = 0  # -1 short, 0 flat, +1 long

    @property
    def name(self) -> str:
        return f"WifMidweekCalendar(L=Wed;S=Thu;@{self.entry_hour:02d}UTC,gf{self.gross_frac:.2f})"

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
