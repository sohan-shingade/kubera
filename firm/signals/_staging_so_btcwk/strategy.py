"""BtcWeeklyMagnitudeReversal — fade BTC-PERP after a large weekly move.

Hypothesis: large weekly directional moves in BTC-PERP overshoot for the
same weekend-illiquidity / Friday-options-expiry / retail-FOMO reasons
documented on SOL-PERP and ETH-PERP, but BTC carries roughly one-third
the realized volatility of SOL so the magnitude filter is proportionally
lower (~2.5% weekly vs 5% SOL, 3.5% ETH). At each Monday 00:00 UTC bar
the trailing 168h close-to-close return is computed; when its absolute
value clears the threshold, the strategy enters a market order in the
OPPOSITE direction at 90% of equity and holds for the next 168h. Flat
weeks have nothing to overshoot — the magnitude filter is mechanistic.

Mechanism (named participants, named frictions):
  * Crypto perp markets see disproportionately retail-driven directional
    flow into Friday-Sunday because liquidity provision shrinks on
    weekends — most US/EU prop desks (Wintermute London, GSR, Cumberland,
    Galaxy) reduce gross over Saturday/Sunday and the cross-venue basis
    arbs that anchor BTC-PERP to spot widen out.
  * Retail momentum chasers crowd into one-sided positioning over that
    low-liquidity window, which gets revealed as overshoot when Asia
    desks (Wintermute Singapore, GSR HK, Amber HK) re-mark and lean
    against the position from Sunday 22:00 UTC onward.
  * Friday weekly options expiry on Deribit creates a separate Monday
    repositioning bid — delta-hedging desks flip BTC-PERP hedges into
    the new weekly call/put structure on Monday morning. BTC has the
    deepest Deribit options book so this driver is, if anything, more
    pronounced on BTC than on SOL/ETH.
  * Why it persists (capacity): the largest weekend-active BTC-PERP
    desks have on-venue inventory limits in the low-tens-of-millions per
    side, so the residual overshoot doesn't fully close before Monday
    open. Hyperliquid HLP runs ~$200M cumulative cap but per-symbol
    weekend inventory is much lower.
  * Why it persists (behavioral): retail FOMO into Friday/weekend rallies
    is not arbed away because the funding cost over a single week is too
    small to deter retail and too small for institutional flow to scale
    into without moving the market.

Mechanics (single-market, hourly bars, weekly cadence):
  1. At every hourly BTC-PERP bar, check whether the current bar is the
     Monday 00:00 UTC boundary (epoch_day-of-week=0 AND hour=0).
  2. If currently holding from the prior week, close the position first.
  3. If not enough history (< weekly_lookback_h+1 bars), return flat.
  4. Compute weekly_return = (close_t - close_{t-168h}) / close_{t-168h}.
  5. If |weekly_return| < min_move_pct (2.5%), stay flat for the next week.
  6. Else enter a market order in the OPPOSITE direction at 90% of equity.

Single execution venue: Hyperliquid. Single market: BTC-PERP. Pyth-priced
hourly candles only — no funding read, no orderbook, no oracle reads.
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


_DOW_OFFSET_MONDAY_ZERO = 3  # 1970-01-01 was Thursday; +3 makes Monday=0


class BtcWeeklyMagnitudeReversal(Strategy):
    """Fade BTC-PERP at Monday 00:00 UTC when prior 168h |return| > 2.5%."""

    def __init__(
        self,
        weekly_lookback_h: int = 168,
        min_move_pct: float = 0.025,
        position_size_pct: float = 0.9,
    ):
        self.weekly_lookback_h = int(weekly_lookback_h)
        self.min_move_pct = float(min_move_pct)
        self.position_size_pct = float(position_size_pct)
        self._entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"BtcWeeklyMagnitudeReversal("
            f"lkb={self.weekly_lookback_h}h,thr={self.min_move_pct})"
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

        # Roll prior week's position before re-evaluating.
        if self._entry_side is not None:
            ctx.close_position(candle.market)
            self._entry_side = None

        if len(history) < self.weekly_lookback_h + 1:
            return Signal.HOLD

        past_close = float(history[-self.weekly_lookback_h].close)
        cur_close = float(candle.close)
        if past_close <= 0.0 or cur_close <= 0.0:
            return Signal.HOLD

        weekly_ret = (cur_close - past_close) / past_close
        if abs(weekly_ret) < self.min_move_pct:
            return Signal.HOLD

        equity = float(getattr(getattr(ctx, "account", None), "equity", 0.0) or 0.0)
        if equity <= 0:
            return Signal.HOLD
        size = (equity * self.position_size_pct) / cur_close
        if size <= 0:
            return Signal.HOLD

        if weekly_ret > 0:
            ctx.market_order("BTC-PERP", Side.SHORT, size, venue="hyperliquid")
            self._entry_side = Side.SHORT
        else:
            ctx.market_order("BTC-PERP", Side.LONG, size, venue="hyperliquid")
            self._entry_side = Side.LONG
        return Signal.HOLD
