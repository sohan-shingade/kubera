"""AVAX BTC-beta residual continuation.

AVAX idiosyncratic dislocations (single-name flows, ecosystem news, thin alt
liquidation pockets on Hyperliquid) push AVAX away from its BTC-driven fair
value. Market-makers hedge the cheap BTC beta but cannot instantly offload the
idiosyncratic leg (thin single-alt depth), so the residual push persists for
hours. Trade AVAX in the direction of its trailing residual return.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxResidCont(Strategy):
    """Long/short AVAX-PERP in the direction of its trailing BTC-beta residual."""

    EXEC_MARKET = "AVAX-PERP"
    REF_MARKET = "BTC-PERP"

    def __init__(
        self,
        beta_window: int = 168,
        resid_lookback: int = 168,
        min_hold_hours: int = 12,
        long_only: bool = False,
        gross_frac: float = 1.0,
    ):
        self.beta_window = beta_window
        self.resid_lookback = resid_lookback
        self.min_hold_hours = min_hold_hours
        self.long_only = long_only
        self.gross_frac = gross_frac
        self._pos = 0
        self._entry_ts: Optional[int] = None
        self._held_count = 10 ** 9

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return (
            f"AvaxResidCont(b{self.beta_window}h,k{self.resid_lookback}h,"
            f"h{self.min_hold_hours},{leg})"
        )

    def reset(self) -> None:
        self._pos = 0
        self._entry_ts = None
        self._held_count = 10 ** 9

    @staticmethod
    def _logrets(candles) -> List[float]:
        out = []
        prev = None
        for c in candles:
            cl = c.close
            if prev is not None and prev > 0 and cl > 0:
                out.append(math.log(cl / prev))
            prev = cl
        return out

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        need = self.beta_window + self.resid_lookback + 2
        a = ctx.get_candles(self.EXEC_MARKET, lookback=need)
        b = ctx.get_candles(self.REF_MARKET, lookback=need)
        if a is None or b is None or len(a) < need or len(b) < need:
            return Signal.HOLD

        # dedup by ts (venue-dup safety), keep first occurrence
        def dedup(cs):
            seen = {}
            for c in cs:
                if c.ts not in seen:
                    seen[c.ts] = c
            return [seen[t] for t in sorted(seen)]

        a = dedup(a)
        b = dedup(b)
        # align on common timestamps
        bmap = {c.ts: c for c in b}
        al = [c for c in a if c.ts in bmap]
        if len(al) < need:
            return Signal.HOLD
        bl = [bmap[c.ts] for c in al]

        ra = self._logrets(al)
        rb = self._logrets(bl)
        n = min(len(ra), len(rb))
        ra = ra[-n:]
        rb = rb[-n:]
        if n < self.beta_window + self.resid_lookback:
            return Signal.HOLD

        # rolling beta over the most recent beta_window bars (excluding current),
        # then residual series over the resid_lookback window.
        # Compute residual for each of the last resid_lookback bars using a
        # trailing beta_window ending just before that bar.
        resid_sum = 0.0
        valid = 0
        for j in range(n - self.resid_lookback, n):
            lo = j - self.beta_window
            if lo < 0:
                continue
            xs = rb[lo:j]
            ys = ra[lo:j]
            mx = sum(xs) / len(xs)
            my = sum(ys) / len(ys)
            sxx = sum((x - mx) * (x - mx) for x in xs)
            sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
            beta = (sxy / sxx) if sxx > 0 else 0.0
            resid_sum += ra[j] - beta * rb[j]
            valid += 1
        if valid == 0:
            return Signal.HOLD

        if resid_sum > 0:
            tgt = 1
        elif resid_sum < 0:
            tgt = -1 if not self.long_only else 0
        else:
            tgt = 0

        self._held_count += 1
        if tgt == self._pos:
            return Signal.HOLD
        if self._pos != 0 and self._held_count < self.min_hold_hours:
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
        if tgt != 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    side = Side.LONG if tgt > 0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = tgt
                    self._entry_ts = candle.ts
                    self._held_count = 0
        return Signal.HOLD
