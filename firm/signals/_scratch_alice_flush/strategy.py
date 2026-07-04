"""WIF capitulation flush-reversion (single-market, long-only).

After a sharp multi-hour DOWN-flush in WIF-PERP we go long and hold for a fixed
window, betting the overshoot snaps back. Mechanism: a down-flush is a cluster of
long liquidations hitting the perp book as the oracle drops; the liquidation engine
market-sells at any price and HLP (Hyperliquid's passive vault) plus a thin set of
arb desks absorb the overshoot below fair value. Once the forced-seller cohort is
exhausted (margin calls stop firing), the warehoused inventory is unwound and price
reverts up. The bounce is the liquidity-provision premium the absorber demands for
carrying unhedged inventory through the cascade. It persists because the balance
sheet backstopping alt-perp cascades is capacity-limited and WIF is a low-cap meme
too small for the largest desks to fully arb the overshoot away.

Reproducibility notes:
- Hourly bars. CLOCK-INDEPENDENT: one decision per UTC hour, hold gated by candle.ts
  (not call count) so a duplicated primary bar cannot corrupt the holding clock or
  the flush lookback.
- WIF-PERP is single-venue pyth in the store; a defensive venue=='pyth' filter is
  applied anyway so a future multi-venue backfill cannot poison the price stream.
- Long-only: the mechanism is a capitulation bounce, not a two-sided edge.
- Backtest config: include_funding=True (a long-only alt pays funding; the headline
  Sharpe is net of both 5bp taker fees and funding).
"""

from typing import Dict, List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class WifFlushReversion(Strategy):
    """Long WIF after a deep down-flush; timed exit; flat otherwise."""

    PRIMARY = "WIF-PERP"

    def __init__(
        self,
        flush_lb: int = 36,        # hours over which the flush is measured
        flush_thr: float = -0.18,  # trailing return that defines a capitulation
        hold: int = 24,            # hours to hold the long after entry
        gross_frac: float = 0.45,  # notional as a fraction of equity (sized to ~20% dd rail)
    ):
        self.flush_lb = flush_lb
        self.flush_thr = flush_thr
        self.hold = hold
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1

    @property
    def name(self) -> str:
        return (
            f"WifFlushReversion(lb{self.flush_lb}h,thr{self.flush_thr:.2f},"
            f"H{self.hold}h,gf{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_hour = None
        self._hold_until = -1

    def _hourly_closes(self, candles: List[Candle]) -> Dict[int, float]:
        """UTC-hour index -> pyth close (deduped across any venue rows)."""
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 3600] = c.close
        return out

    def _flush_return(self, history: List[Candle], current_hour: int) -> Optional[float]:
        """Trailing flush_lb-hour return ending at the current hour."""
        dc = self._hourly_closes(history)
        h_now = current_hour
        h_then = h_now - self.flush_lb
        if h_now not in dc or h_then not in dc:
            return None
        p0, p1 = dc[h_then], dc[h_now]
        if p0 <= 0 or p1 <= 0:
            return None
        return p1 / p0 - 1.0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD  # one decision per UTC hour
        self._last_hour = hour

        in_position = any(p.market == self.PRIMARY for p in ctx.positions)

        # still inside the timed hold -> keep the long
        if hour <= self._hold_until:
            return Signal.HOLD

        # hold expired: flatten before looking for a fresh flush
        if in_position:
            ctx.close_position(self.PRIMARY)

        # history is the primary stream up to (and including) the current bar.
        seq = list(history) + [candle]
        ret = self._flush_return(seq, current_hour=hour)
        if ret is None or ret > self.flush_thr:
            return Signal.HOLD

        price = candle.close
        equity = ctx.account.equity
        if price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = self.gross_frac * equity
        ctx.market_order(self.PRIMARY, Side.LONG, notional / price)
        self._hold_until = hour + self.hold - 1
        return Signal.HOLD
