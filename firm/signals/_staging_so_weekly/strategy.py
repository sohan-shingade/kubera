"""SOL-PERP weekly fade requiring price-funding alignment.

Hypothesis: A large weekly directional move that is ALSO accompanied by
strongly one-sided funding (longs paying disproportionately when price
rallied, or shorts paying when price fell) is the regime where weekend
retail leverage is most crowded and the largest unwinds materialize at
the Monday Asia open. A large move WITHOUT one-sided funding is not
crowd-positioning — it can be info-driven and won't reliably revert.
The double filter — price AND funding — dramatically tightens the trade
selection vs. price-only weekly fades and concentrates exposure to the
session boundary at which dispersion desks (Wintermute Singapore, GSR HK,
Cumberland Asia) re-mark inventory.

Mechanic:
  * At each Monday 00:00 UTC bar, compute:
      r_168h = SOL-PERP 168h close-to-close return
      f_168h = sum of trailing 168 hourly HL SOL-PERP funding rates
  * If sign(r_168h) != sign(f_168h), no positioning conflict to fade -> flat.
  * If |r_168h| < 0.04, weekly move not extreme -> flat.
  * If |f_168h| < 0.0035, funding pressure not extreme (~5 bp/week
    annualized hourly funding sum threshold) -> flat.
  * Else enter a market order in the OPPOSITE direction to r_168h sized
    to ~85% of equity. Hold for 168h, close at next Monday 00:00 UTC bar
    before re-evaluating.

Single-market, single-venue (Hyperliquid). Uses HL funding via
ctx.get_funding_rates("SOL-PERP", lookback=168). No look-ahead: both
r_168h and f_168h are computed from data strictly preceding the
decision bar's close.
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


_DOW_OFFSET_MONDAY_ZERO = 3  # 1970-01-01 was Thursday; +3 makes Monday=0


class SolWeeklyPriceFundingFade(Strategy):
    """Fade SOL-PERP at Monday 00:00 UTC when weekly price AND funding align."""

    def __init__(
        self,
        weekly_lookback_h: int = 168,
        min_move_pct: float = 0.04,
        min_funding_sum: float = 0.0035,
        position_size_pct: float = 0.85,
    ):
        self.weekly_lookback_h = int(weekly_lookback_h)
        self.min_move_pct = float(min_move_pct)
        self.min_funding_sum = float(min_funding_sum)
        self.position_size_pct = float(position_size_pct)
        self._entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"SolWeeklyPriceFundingFade("
            f"lkb={self.weekly_lookback_h}h,r{self.min_move_pct},"
            f"f{self.min_funding_sum})"
        )

    def reset(self) -> None:
        self._entry_side = None

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        ts = int(candle.ts)
        hour = (ts // 3600) % 24
        epoch_day = ts // 86400
        dow = (epoch_day + _DOW_OFFSET_MONDAY_ZERO) % 7

        if not (hour == 0 and dow == 0):
            return Signal.HOLD

        # Roll prior position before re-evaluating.
        if self._entry_side is not None:
            ctx.close_position(candle.market)
            self._entry_side = None

        if len(history) < self.weekly_lookback_h + 1:
            return Signal.HOLD

        past_close = float(history[-self.weekly_lookback_h].close)
        cur_close = float(candle.close)
        if past_close <= 0.0 or cur_close <= 0.0:
            return Signal.HOLD

        r_168h = (cur_close - past_close) / past_close
        if abs(r_168h) < self.min_move_pct:
            return Signal.HOLD

        funding = ctx.get_funding_rates("SOL-PERP", lookback=self.weekly_lookback_h)
        if not funding or len(funding) < 24:
            return Signal.HOLD
        f_168h = float(sum(rate for _ts, rate in funding))
        if abs(f_168h) < self.min_funding_sum:
            return Signal.HOLD

        # Require sign alignment (price and funding both positive or both negative).
        if (r_168h > 0) != (f_168h > 0):
            return Signal.HOLD

        equity = float(getattr(getattr(ctx, "account", None), "equity", 0.0) or 0.0)
        if equity <= 0:
            return Signal.HOLD
        size = (equity * self.position_size_pct) / cur_close
        if size <= 0:
            return Signal.HOLD

        if r_168h > 0:
            ctx.market_order("SOL-PERP", Side.SHORT, size, venue="hyperliquid")
            self._entry_side = Side.SHORT
        else:
            ctx.market_order("SOL-PERP", Side.LONG, size, venue="hyperliquid")
            self._entry_side = Side.LONG
        return Signal.HOLD
