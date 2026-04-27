"""SOL-PERP daily Asia-session continuation at London open (08:00 UTC).

Hypothesis: SOL-PERP returns generated during the Asia session (roughly
00:00-08:00 UTC) on Hyperliquid are produced into thinner taker liquidity
than the EU/US sessions and disproportionately reflect retail-leverage
positioning shifts (Korean / SEA perp prop accounts, Tether-pair swing
books) that have not yet been absorbed by the deeper EU/US dispersion
desks. When the trailing 24h close-to-close move printed at the 08:00
UTC bar exceeds ~4 percent in absolute magnitude, that move encodes
information / positioning that the EU/US session digests by EXTENDING
the move (rather than fading it) — discretionary CTAs and trend-
following allocators (KEEL, Lynx, Aspect crypto sleeves) ramp exposure
into the directional Asia signal because their internal trend models
treat the 24h horizon as a confirming filter on the 168h trend. We trade
WITH the prior 24h direction; this is the 1-day momentum effect
(Jegadeesh-Titman repackaged for crypto) timed to the session-handover
where allocator flow concentrates.

Mechanic:
  * At each 08:00 UTC bar, look at the trailing 24h close-to-close return.
  * If |r_24h| < 0.04 (4%), stay flat for the day.
  * Otherwise enter a market order in the SAME direction sized to ~80% of
    equity, on Hyperliquid. Hold for 24 hours, then close at the next
    08:00 UTC bar before re-evaluating.

Single-market, single-venue. No look-ahead: r_24h uses only history
strictly preceding the decision bar's close.
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolAsiaSessionContinuation(Strategy):
    """Continue SOL-PERP at 08:00 UTC when prior 24h |return| > min_move_pct."""

    def __init__(
        self,
        lookback_h: int = 24,
        min_move_pct: float = 0.04,
        position_size_pct: float = 0.8,
    ):
        self.lookback_h = int(lookback_h)
        self.min_move_pct = float(min_move_pct)
        self.position_size_pct = float(position_size_pct)
        self._entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"SolAsiaSessionContinuation(lkb={self.lookback_h}h,"
            f"thr={self.min_move_pct})"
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

        # Only act at 08:00 UTC bars.
        if hour != 8:
            return Signal.HOLD

        # Roll: close any open position from the prior day before re-entering.
        if self._entry_side is not None:
            ctx.close_position(candle.market)
            self._entry_side = None

        if len(history) < self.lookback_h + 1:
            return Signal.HOLD

        past_close = float(history[-self.lookback_h].close)
        cur_close = float(candle.close)
        if past_close <= 0.0 or cur_close <= 0.0:
            return Signal.HOLD

        r_24h = (cur_close - past_close) / past_close
        if abs(r_24h) < self.min_move_pct:
            return Signal.HOLD

        equity = float(getattr(getattr(ctx, "account", None), "equity", 0.0) or 0.0)
        if equity <= 0:
            return Signal.HOLD
        size = (equity * self.position_size_pct) / cur_close
        if size <= 0:
            return Signal.HOLD

        # Continuation: positive overnight return -> long SOL.
        if r_24h > 0:
            ctx.market_order("SOL-PERP", Side.LONG, size, venue="hyperliquid")
            self._entry_side = Side.LONG
        else:
            ctx.market_order("SOL-PERP", Side.SHORT, size, venue="hyperliquid")
            self._entry_side = Side.SHORT
        return Signal.HOLD
