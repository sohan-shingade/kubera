"""ETH-PERP turn-of-month long / mid-month short calendar.

The turn of the calendar month is the densest flow window in perp crypto, and
the flows are mechanical rather than informational. Three named participants
cluster there: (1) CME and offshore monthly futures/options expire on the last
Friday/last business day, so dealers and basis desks unwind and re-roll hedges
into month-end, deleveraging then re-levering across the turn; (2) trend-funds
and structured-product issuers rebalance to target weights on the last/first
business day of the month (the canonical "month-end rebalance" flow that is well
documented in equities and FX and carries into the largest, most institutional
crypto, ETH); (3) start-of-month recurring retail inflows — exchange salary/SIP
auto-buys and fund subscription cycles that settle on the 1st. The net of (1)+(2)
deleveraging into the last day and (3) re-allocation on the 1st-2nd is a
persistent turn-of-month bid. Mid-month (roughly the 12th-18th) is the
flow-quiet trough between these cycles with no comparable mechanical bid.

Why it persists: the flow is calendar-mechanical and price-insensitive (a
rebalancer must trade on its mandated date regardless of level), and the desk
that would front-run/arb it away is capacity-constrained — pre-positioning days
ahead means warehousing ETH directional risk across macro headline windows, and
the edge per cycle is small relative to that inventory risk, so it is only
partially arbitraged and recurs every month.

We hold ETH LONG across the turn window (last `w_end` days of the month plus the
first `w_start` days) and SHORT across the mid-month trough (`mid_lo`..`mid_hi`),
flat otherwise. Symmetric L/S, so it is a calendar timing edge, not ETH-long
beta. Fixed fractional sizing keeps fills deterministic and turnover low
(~4 transitions/month). Calendar fields are derived from the candle unix
timestamp with pure integer date arithmetic (datetime is not on the import
whitelist).
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


def _civil_from_days(z: int):
    """Gregorian (year, month, day) from days since 1970-01-01. Hinnant's algorithm."""
    z += 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097                      # [0, 146096]
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365   # [0, 399]
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)                   # [0, 365]
    mp = (5 * doy + 2) // 153                    # [0, 11]
    d = doy - (153 * mp + 2) // 5 + 1            # [1, 31]
    m = mp + 3 if mp < 10 else mp - 9            # [1, 12]
    return (y + 1 if m <= 2 else y), m, d


def _days_in_month(y: int, m: int) -> int:
    if m == 2:
        leap = (y % 4 == 0) and (y % 100 != 0 or y % 400 == 0)
        return 29 if leap else 28
    return 31 if m in (1, 3, 5, 7, 8, 10, 12) else 30


class EthTurnOfMonth(Strategy):
    """ETH-PERP: long the turn-of-month flow window, short the mid-month trough."""

    EXEC_MARKET = "ETH-PERP"

    def __init__(
        self,
        w_start: int = 2,        # first w_start days of month -> long
        w_end: int = 2,          # last w_end days of month -> long
        mid_lo: int = 12,        # mid-month short window start
        mid_hi: int = 18,        # mid-month short window end
        frac: float = 1.0,       # fixed leverage fraction
    ):
        self.w_start = w_start
        self.w_end = w_end
        self.mid_lo = mid_lo
        self.mid_hi = mid_hi
        self.frac = frac
        self._cur_frac: float = 0.0

    @property
    def name(self) -> str:
        return (
            f"EthTurnOfMonth(s{self.w_start},e{self.w_end},"
            f"mid{self.mid_lo}-{self.mid_hi})"
        )

    def reset(self) -> None:
        self._cur_frac = 0.0

    def _target(self, ts: int) -> float:
        y, m, d = _civil_from_days(ts // 86400)
        dim = _days_in_month(y, m)
        if d <= self.w_start or d > dim - self.w_end:
            return self.frac          # turn-of-month long
        if self.mid_lo <= d <= self.mid_hi:
            return -self.frac         # mid-month short
        return 0.0                    # flat

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        target = self._target(candle.ts)
        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac
        if abs(target - cur) < 1e-9:
            return
        eq = ctx.account.equity
        if eq <= 0:
            return
        # Direction flip (or through flat): flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.EXEC_MARKET)
            self._cur_frac = 0.0
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._cur_frac = target
