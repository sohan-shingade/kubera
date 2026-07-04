"""Dollar-neutral intermediate-horizon ("echo") momentum on an alt-perp panel.

Within a 16-name alt-perp panel, rank names by their summed daily log return
over the intermediate-lag window [-180d, -60d) (skipping the most recent two
months of attention-driven flow). Long the 3 strongest, short the 3 weakest,
equal-dollar, rebalanced every 168h with rank-hysteresis exits (a held leg is
closed only when its rank leaves the top/bottom-5 band) so positions are not
churned on small rank moves. Daily closes are aggregated in-strategy from the
hourly feed so the construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltEchoMomentum(Strategy):
    """Long top-3 / short bottom-3 alts by [-180d,-60d) return, rank-hysteresis exits."""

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
        gross_frac: float = 0.50,
        min_coverage: float = 0.90,
        min_breadth: int = 8,
        hysteresis_rank: int = 5,
    ):
        self.far_days = far_days
        self.near_days = near_days
        self.n_legs = n_legs
        self.rebalance_hours = rebalance_hours
        self.gross_frac = gross_frac
        self.min_coverage = min_coverage
        self.min_breadth = min_breadth
        self.hysteresis_rank = hysteresis_rank
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltEchoMomentum(w[{self.far_days}d,{self.near_days}d),"
            f"K{self.n_legs},h{self.hysteresis_rank},rb{self.rebalance_hours}h,g{self.gross_frac:.2f})"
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
        n = len(order)
        hyst = min(self.hysteresis_rank, n)
        long_band = set(order[-hyst:])        # a held long survives in this band
        short_band = set(order[:hyst])        # a held short survives in this band

        # Rank-hysteresis: keep held legs whose rank is still inside the band;
        # close the rest. This cuts churn so fill-noise cannot dominate PnL.
        kept_long, kept_short = set(), set()
        for pos in list(ctx.positions):
            m = pos.market
            if pos.side == Side.LONG and m in long_band:
                kept_long.add(m)
            elif pos.side == Side.SHORT and m in short_band:
                kept_short.add(m)
            else:
                ctx.close_position(m)

        # Top up to n_legs per side from the strongest/weakest non-held names.
        new_long, new_short = [], []
        for m in reversed(order):             # strongest first
            if len(kept_long) + len(new_long) >= self.n_legs:
                break
            if m not in kept_long and m not in kept_short:
                new_long.append(m)
        for m in order:                       # weakest first
            if len(kept_short) + len(new_short) >= self.n_legs:
                break
            if m not in kept_short and m not in kept_long and m not in new_long:
                new_short.append(m)

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m, side in [(m, Side.LONG) for m in new_long] + [
            (m, Side.SHORT) for m in new_short
        ]:
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
