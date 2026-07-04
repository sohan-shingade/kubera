"""Cross-sectional funding-change reversion across liquid Hyperliquid alt perps.

Mechanism: rank a fixed basket of eight liquid HL alt perps by the CHANGE in
their daily-summed Hyperliquid funding over a trailing 14-day separation
(the last completed day's funding sum minus the sum 14 days earlier). A sharp
relative DROP in a name's funding marks de-crowding / capitulation of the
levered-long cohort in that single perp — longs have just unwound, so the perp is
left oversold relative to its peers and reverts UP; a sharp relative RISE marks
fresh long-crowding that reverts DOWN. We go long the bottom-K funding-changers
and short the top-K, equal weight, dollar-neutral, rebalanced daily.

This is a CROSS-SECTIONAL funding factor distinct from (a) funding-LEVEL carry
(cross_sectional_funding, dead on this universe), (b) funding-vol stability (dead),
and (c) price-residual reversion (PCA). The signal is the rate-of-change of
positioning crowding, not its level, and it is taken relative to the basket so the
basket beta cancels.

Multi-market construction: the universe is the eight basket names, so the engine
runs the Python path and ctx.get_candles / ctx.get_funding_rates serve real
per-market history. Daily closes and daily funding sums are rebuilt in-strategy
from the hourly feeds so the construct is identical at the reviewer's default
hourly resolution; the rank reference is the last FULLY-COMPLETED UTC day (day-1),
because the forming day's funding sum is only one hour old at decision time. A
defensive venue=='pyth' candle filter guards against the BTC/ETH/SOL 4-venue
duplication if the basket is ever edited (the current basket is all single-venue).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltFundingChangeReversion(Strategy):
    """Long the biggest funding-droppers / short the biggest funding-risers."""

    UNIVERSE = [
        "ARB-PERP", "AVAX-PERP", "BNB-PERP", "DOGE-PERP",
        "LINK-PERP", "XRP-PERP", "SUI-PERP", "TIA-PERP",
    ]

    def __init__(
        self,
        change_window_days: int = 14,
        k: int = 3,
        gross_frac: float = 0.60,
    ):
        self.change_window_days = change_window_days
        self.k = k
        self.gross_frac = gross_frac
        self._last_day: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltFundingChangeReversion(W{self.change_window_days}d,"
            f"K{self.k},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_day = None

    # --- helpers ---
    def _daily_funding(self, rates) -> Dict[int, float]:
        out: Dict[int, float] = {}
        if not rates:
            return out
        for ts, rate in rates:
            out[ts // 86400] = out.get(ts // 86400, 0.0) + float(rate)
        return out

    def _funding_change(self, ctx, market: str, ref_day: int) -> Optional[float]:
        rates = ctx.get_funding_rates(market, lookback=(self.change_window_days + 6) * 24)
        fd = self._daily_funding(rates)
        dW = ref_day - self.change_window_days
        if ref_day not in fd or dW not in fd:
            return None
        return fd[ref_day] - fd[dW]

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = [
            c for c in ctx.get_candles(market, lookback=2)
            if getattr(c, "venue", "pyth") == "pyth"
        ]
        if not candles:
            return None
        return candles[-1].close

    # --- main ---
    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = candle.ts // 86400
        if self._last_day is not None and day == self._last_day:
            return Signal.HOLD
        self._last_day = day

        # Rank on the last fully-completed UTC day (day-1) vs day-1-W.
        ref_day = day - 1
        changes: Dict[str, float] = {}
        for m in self.UNIVERSE:
            ch = self._funding_change(ctx, m, ref_day=ref_day)
            if ch is not None:
                changes[m] = ch
        if len(changes) < 2 * self.k:
            return Signal.HOLD

        order = sorted(changes.keys(), key=lambda m: changes[m])
        longs = set(order[: self.k])           # biggest funding DROPPERS -> long
        shorts = set(order[-self.k:])          # biggest funding RISERS  -> short

        equity = ctx.account.equity
        if equity <= 0:
            return Signal.HOLD
        per_name_notional = (self.gross_frac * equity) / (2.0 * self.k)

        cur: Dict[str, Side] = {}
        for pos in list(ctx.positions):
            cur[pos.market] = pos.side

        for m in self.UNIVERSE:
            want: Optional[Side] = None
            if m in longs:
                want = Side.LONG
            elif m in shorts:
                want = Side.SHORT
            held = cur.get(m)

            if want is None:
                if held is not None:
                    ctx.close_position(m)
                continue
            if held == want:
                continue  # hysteresis -> low turnover when ranks persist
            if held is not None:
                ctx.close_position(m)
            price = self._latest_price(ctx, m)
            if price is None or price <= 0:
                continue
            ctx.market_order(m, want, per_name_notional / price)

        return Signal.HOLD
