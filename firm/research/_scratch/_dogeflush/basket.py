"""Alt-basket capitulation flush-reversion (multi-market, long-only).

We watch a basket of eight clean single-venue alt perps. Whenever ANY name posts a
deep down-flush over the trailing window, we go long THAT name and hold for a fixed
horizon, betting the forced-liquidation overshoot snaps back.

Mechanism (per name): a down-flush is a cluster of long liquidations hitting the
perp book as the oracle drops; the liquidation engine market-sells at any price and
HLP (Hyperliquid's passive vault) plus a thin set of arb desks absorb the overshoot
below fair value. Once the forced-seller cohort is exhausted (margin calls stop
firing) the warehoused inventory is unwound and price reverts up. The bounce is the
liquidity-provision premium the absorber demands for carrying unhedged inventory
through the cascade. It persists because the balance sheet backstopping alt-perp
cascades is capacity-limited and individual alts are too small for the largest desks
to fully arb the overshoot away. Pooling across eight names turns a sparse per-name
edge into a continuously-deployed book and diversifies idiosyncratic cascade risk.

Reproducibility notes:
- Multi-market universe forces Flint's Python path, so ctx.get_candles works for
  every basket name. CLOCK-INDEPENDENT: one decision per UTC hour; per-name holds
  gated by candle.ts (not call count).
- Every basket name is single-venue pyth; a defensive venue=='pyth' filter is applied
  so a future multi-venue backfill cannot poison a price stream. BTC/ETH/SOL are
  deliberately EXCLUDED (their candle rows carry a duplicate-venue poison).
- Long-only: the mechanism is a capitulation bounce, not a two-sided edge.
"""

from typing import Dict, List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBasketFlushReversion(Strategy):
    """Long any basket alt after a deep down-flush; per-name timed exit."""

    BASKET = [
        "ARB-PERP", "BNB-PERP", "DOGE-PERP", "XRP-PERP",
        "SEI-PERP", "TIA-PERP", "OP-PERP", "RENDER-PERP",
    ]

    def __init__(
        self,
        flush_lb: int = 48,        # hours over which the flush is measured
        flush_thr: float = -0.18,  # trailing return that defines a capitulation
        hold: int = 72,            # hours to hold each long after entry
        per_name_frac: float = 0.15,  # notional per entry as a fraction of equity
    ):
        self.flush_lb = flush_lb
        self.flush_thr = flush_thr
        self.hold = hold
        self.per_name_frac = per_name_frac
        self._last_hour: Optional[int] = None
        self._hold_until: Dict[str, int] = {}

    @property
    def name(self) -> str:
        return (
            f"AltBasketFlushReversion(n{len(self.BASKET)},lb{self.flush_lb}h,"
            f"thr{self.flush_thr:.2f},H{self.hold}h,f{self.per_name_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_hour = None
        self._hold_until = {}

    def _hourly_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 3600] = c.close
        return out

    def _flush_return(self, ctx, market: str, current_hour: int) -> Optional[float]:
        """Trailing flush_lb-hour return for `market` ending at the last completed hour."""
        dc = self._hourly_closes(ctx.get_candles(market, lookback=self.flush_lb + 8))
        h_now = current_hour - 1            # last fully-formed hour
        h_then = h_now - self.flush_lb
        if h_now not in dc or h_then not in dc:
            return None
        p0, p1 = dc[h_then], dc[h_now]
        if p0 <= 0 or p1 <= 0:
            return None
        return p1 / p0 - 1.0

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        cs = [c for c in ctx.get_candles(market, lookback=2)
              if getattr(c, "venue", "pyth") == "pyth"]
        if not cs:
            return None
        return cs[-1].close

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD  # one decision per UTC hour
        self._last_hour = hour

        open_markets = {p.market for p in ctx.positions}

        # 1) expire holds
        for m in list(self._hold_until.keys()):
            if hour > self._hold_until[m]:
                if m in open_markets:
                    ctx.close_position(m)
                del self._hold_until[m]

        # 2) look for fresh flushes among names we are NOT already holding
        equity = ctx.account.equity
        if equity <= 0:
            return Signal.HOLD
        for m in self.BASKET:
            if m in self._hold_until:
                continue  # already in a timed hold for this name
            ret = self._flush_return(ctx, m, current_hour=hour)
            if ret is None or ret > self.flush_thr:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0:
                continue
            notional = self.per_name_frac * equity
            ctx.market_order(m, Side.LONG, notional / price)
            self._hold_until[m] = hour + self.hold - 1

        return Signal.HOLD
