"""BTC volatility-managed long/flat timing (Moreira-Muir, crypto application).

Realized variance is strongly autocorrelated (ARCH) while returns are not. A
spike in realized variance forecasts continued high variance but NOT a
proportionally higher expected return, so the reward-to-risk ratio collapses in
high-vol regimes. The friction: mandate-constrained vol-targeting funds and
risk-parity desks de-lever mechanically when realized vol rises (and HLP /
market-makers widen and cut inventory), depressing forward Sharpe precisely in
those windows. We therefore hold BTC long only in CALM regimes (trailing daily
realized vol below its own rolling median) and go FLAT in turbulent regimes,
avoiding the negative-Sharpe high-vol tail rather than trying to short it.

Long/flat only (no short). Operates on hourly candles but builds a daily close
series internally so the signal is identical whether the bridge feeds hourly or
daily bars (resolution-robust). One decision per UTC day, held across the day.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcVolManagedLongFlat(Strategy):
    """Long BTC-PERP in calm vol regimes, flat in turbulent ones (daily RV vs rolling median)."""

    EXEC_MARKET = "BTC-PERP"

    def __init__(
        self,
        lb_days: int = 20,        # trailing daily realized-vol lookback
        med_days: int = 40,       # rolling median window for the regime threshold
        gross_frac: float = 1.0,  # fraction of equity deployed when long
    ):
        self.lb_days = lb_days
        self.med_days = med_days
        self.gross_frac = gross_frac
        self._cur_day: Optional[int] = None
        self._cur_close: Optional[float] = None
        self._day_closes: deque = deque()   # finalized daily closes
        self._pos: int = 0

    @property
    def name(self) -> str:
        return f"BtcVolManagedLongFlat(lb{self.lb_days}d,med{self.med_days}d,g{self.gross_frac:.1f})"

    def reset(self) -> None:
        self._cur_day = None
        self._cur_close = None
        self._day_closes = deque()
        self._pos = 0

    def _target_from_dailies(self) -> Optional[int]:
        """Compute long/flat target from the finalized daily-close history."""
        closes = list(self._day_closes)
        need = self.lb_days + self.med_days + 2
        if len(closes) < need:
            return None
        # daily log returns
        rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))
                if closes[i] > 0 and closes[i - 1] > 0]
        if len(rets) < self.lb_days + self.med_days + 1:
            return None
        # trailing realized vol series (std of last lb_days returns), one per day
        rv = []
        for i in range(self.lb_days, len(rets) + 1):
            window = rets[i - self.lb_days:i]
            m = sum(window) / len(window)
            var = sum((x - m) ** 2 for x in window) / len(window)
            rv.append(var ** 0.5)
        if len(rv) < self.med_days + 1:
            return None
        cur = rv[-1]
        hist = rv[-1 - self.med_days:-1]   # prior med_days values, excludes current (causal)
        s = sorted(hist)
        n = len(s)
        med = s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])
        return 1 if cur < med else 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        day = candle.ts // 86400
        new_day = self._cur_day is not None and day != self._cur_day

        if new_day:
            # finalize the just-completed day's close, then act on the new day
            if self._cur_close is not None:
                self._day_closes.append(self._cur_close)
                maxlen = self.lb_days + self.med_days + 5
                while len(self._day_closes) > maxlen:
                    self._day_closes.popleft()

            tgt = self._target_from_dailies()
            if tgt is not None and tgt != self._pos:
                if self._pos != 0:
                    ctx.close_position(self.EXEC_MARKET)
                    self._pos = 0
                if tgt == 1:
                    price = candle.close
                    if price > 0:
                        size = self.gross_frac * ctx.account.equity / price
                        if size > 0:
                            ctx.market_order(self.EXEC_MARKET, Side.LONG, size)
                            self._pos = 1

        self._cur_day = day
        self._cur_close = candle.close
        return Signal.HOLD
