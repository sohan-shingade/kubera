"""Alt-index downside-semivariance regime timing.

The post-capitulation (de-leveraging) risk premium that survives on BTC
time-series but sign-flips on individual alt names — because single-name
liquidation events dominate idiosyncratic RSV — is recovered by measuring the
realized-semivariance ratio on the AGGREGATE equal-weight alt-index return.
When index variance is downside-dominated (RSV high = basket just de-levered),
go long the whole basket equally; when upside-dominated (RSV low = levered
melt-up), stand flat. Slow regime with a 24h min-hold so fills are sparse and
the backtest is reproducible across processes.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltIndexSemivarRegime(Strategy):
    """Long the equal-weight alt basket when index downside-semivariance is high."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "XRP-PERP",
    ]
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        window: int = 504,        # trailing hours for the index RSV ratio
        hi: float = 0.55,         # go long when RSV > hi
        lo: float = 0.45,         # exit (flat) when RSV < lo
        min_breadth: int = 7,     # need this many names aligned to form the index
        gross_frac: float = 1.0,  # total gross split equally across legs
    ):
        self.window = window
        self.hi = hi
        self.lo = lo
        self.min_breadth = min_breadth
        self.gross_frac = gross_frac
        self._rsv: Optional[float] = None
        self._pos: int = 0        # 0 flat, 1 long basket
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltIndexSemivarRegime(W{self.window}h,"
            f"{self.lo:g}/{self.hi:g},b{self.min_breadth},"
            f"g{self.gross_frac:.1f})"
        )

    def reset(self) -> None:
        self._rsv = None
        self._pos = 0
        self._entry_ts = None

    # --- index RSV from aligned multi-market candles ---

    def _index_rsv(self, ctx) -> Optional[float]:
        lookback = self.window + 4
        per_market = {}
        for m in self.MARKETS:
            cs = ctx.get_candles(m, lookback=lookback)
            if not cs:
                continue
            per_market[m] = {c.ts: c.close for c in cs}
        if len(per_market) < self.min_breadth:
            return None
        names = sorted(per_market)
        common = set(per_market[names[0]])
        for m in names[1:]:
            common &= set(per_market[m])
        ts_sorted = sorted(common)
        if len(ts_sorted) < self.window + 2:
            return None
        ts_sorted = ts_sorted[-(self.window + 1):]

        sum_sq = 0.0
        sum_down = 0.0
        prev = None
        for t in ts_sorted:
            rets = []
            for m in names:
                c = per_market[m][t]
                if c <= 0:
                    rets = []
                    break
                rets.append(c)
            if not rets:
                prev = None
                continue
            # equal-weight index level = geometric mean proxy via mean of logs
            lvl = sum(math.log(x) for x in rets) / len(rets)
            if prev is not None:
                r = lvl - prev
                r2 = r * r
                sum_sq += r2
                if r < 0:
                    sum_down += r2
            prev = lvl
        if sum_sq <= 0:
            return None
        return sum_down / sum_sq

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        rsv = self._index_rsv(ctx)
        if rsv is None:
            return Signal.HOLD
        self._rsv = rsv

        # hysteresis target
        if self._pos == 1:
            tgt = 0 if rsv < self.lo else 1
        else:
            tgt = 1 if rsv > self.hi else 0

        ts = candle.ts
        if tgt == self._pos:
            return Signal.HOLD
        if (
            self._pos != 0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.MIN_HOLD_HOURS * 3600
        ):
            return Signal.HOLD

        if self._pos == 1 and tgt == 0:
            for pos in list(ctx.positions):
                ctx.close_position(pos.market)
            self._pos = 0
            self._entry_ts = None
            return Signal.HOLD

        if self._pos == 0 and tgt == 1:
            equity = ctx.account.equity
            leg_notional = self.gross_frac * equity / len(self.MARKETS)
            opened = False
            for m in self.MARKETS:
                cs = ctx.get_candles(m, lookback=1)
                if not cs:
                    continue
                price = cs[-1].close
                if price <= 0 or leg_notional <= 0:
                    continue
                ctx.market_order(m, Side.LONG, leg_notional / price)
                opened = True
            if opened:
                self._pos = 1
                self._entry_ts = ts
        return Signal.HOLD
