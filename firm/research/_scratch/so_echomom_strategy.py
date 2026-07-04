"""Dollar-neutral intermediate-horizon ("echo") momentum on an alt-perp panel.

Within a 16-name alt-perp panel, rank names by their summed daily log return
over the intermediate-lag window [-180d, -60d) (skipping the most recent two
months of attention-driven flow). Long the 3 strongest, short the 3 weakest,
equal-dollar, rebalanced every 168h. Daily closes are aggregated in-strategy
from the hourly feed so the construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltEchoMomentum(Strategy):
    """Long top-3 / short bottom-3 alt perps by [-180d,-60d) trailing return."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "BONK-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "JUP-PERP",
        "LINK-PERP",
        "OP-PERP",
        "PYTH-PERP",
        "RENDER-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "WIF-PERP",
        "XRP-PERP",
    ]

    def __init__(
        self,
        far_days: int = 180,
        near_days: int = 60,
        n_legs: int = 3,
        rebalance_hours: int = 168,
        gross_frac: float = 0.40,
        min_coverage: float = 0.90,
        min_breadth: int = 8,
    ):
        self.far_days = far_days
        self.near_days = near_days
        self.n_legs = n_legs
        self.rebalance_hours = rebalance_hours
        self.gross_frac = gross_frac
        self.min_coverage = min_coverage
        self.min_breadth = min_breadth
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltEchoMomentum(w[{self.far_days}d,{self.near_days}d),"
            f"K{self.n_legs},rb{self.rebalance_hours}h,g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    @staticmethod
    def _daily_closes(candles: List[Candle]) -> Dict[int, float]:
        """Map UTC day index -> last close of that day."""
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _score(self, dc: Dict[int, float], current_day: int) -> Optional[float]:
        """Summed consecutive-day log return over [current_day - far_days,
        current_day - near_days). None if window coverage is below threshold."""
        lo = current_day - self.far_days
        hi = current_day - self.near_days
        total, count = 0.0, 0
        for d in range(lo, hi):
            a, b = dc.get(d - 1), dc.get(d)
            if a is not None and b is not None and a > 0 and b > 0:
                total += math.log(b / a)
                count += 1
        if count < int(self.min_coverage * (hi - lo)):
            return None
        return total

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        if (
            self._last_rebalance_ts is not None
            and ts - self._last_rebalance_ts < self.rebalance_hours * 3600
        ):
            return Signal.HOLD

        current_day = ts // 86400
        lookback_hours = (self.far_days + 10) * 24
        scores: Dict[str, float] = {}
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            dc.pop(current_day, None)  # drop the incomplete day
            s = self._score(dc, current_day)
            if s is not None:
                scores[m] = s
        if len(scores) < self.min_breadth:
            return Signal.HOLD

        order = sorted(scores, key=scores.get)
        longs = set(order[-self.n_legs:])     # strongest echo-window names
        shorts = set(order[: self.n_legs])    # weakest echo-window names

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        # Close positions that left the book or flipped side; keep the rest.
        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        # Open new legs at equal-dollar notional.
        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m, side in target_side.items():
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
