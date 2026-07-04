"""LINK liquidation-flush reversion — long the bounce after a vol-scaled drawdown.

A "flush" is a 48h drawdown that exceeds k times LINK's own trailing realized
volatility (measured over 168h, scaled to the 48h horizon). Such a move is the
signature of a cascading long-liquidation on Hyperliquid: forced, price-
insensitive market-sell flow from the liquidation engine overshoots fair value
because LINK's perp book is too thin to absorb it in real time. Once the
over-levered long cohort is flushed, the marginal forced seller disappears and
price snaps back as dip-buyers / passive MMs (HLP) re-enter. We go LONG for 48h.

The threshold is vol-NORMALIZED (k*sigma), not a fixed percent, so the same
single parameter applies regardless of LINK's volatility regime — no per-market
percent tuning. Long-only: the edge is the post-capitulation bounce.

Sizing: gross_frac=0.50 keeps the full-window max drawdown at the ~20% risk
rail; the signal (Sharpe) is leverage-invariant, this is the risk-resize.

Reproducibility notes:
- Hourly bars. CLOCK-INDEPENDENT: one decision per UTC hour, hold gated by
  candle.ts (hour index, not call count) so a duplicated primary bar cannot
  corrupt the holding clock or the flush lookback.
- Computes everything from the `history` candle stream + the current candle
  (single-market bridge path does not populate ctx.get_candles).
- LINK-PERP is single-venue pyth in the store; a defensive venue=='pyth' filter
  is applied anyway so a future multi-venue backfill cannot poison the stream.
- Backtest config: include_funding=True (a long-only alt pays funding; the
  headline Sharpe is net of both 5bp taker fees and funding).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class LinkFlushReversion(Strategy):
    """Long LINK after a vol-scaled liquidation flush; timed 48h exit."""


    def __init__(
        self,
        market: str = "LINK-PERP",
        lookback: int = 48,     # hours over which the flush drawdown is measured
        vol_window: int = 168,  # hours of hourly returns for the vol estimate
        k: float = 1.5,         # flush = drawdown <= -k * sigma_over_lookback
        hold: int = 48,         # hours to hold the long after entry
        gross_frac: float = 0.50,
    ):
        self.PRIMARY = market
        self.lookback = lookback
        self.vol_window = vol_window
        self.k = k
        self.hold = hold
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1

    @property
    def name(self) -> str:
        return (
            f"LinkFlushReversion(lb{self.lookback}h,k{self.k:.1f}sig,"
            f"H{self.hold}h,vw{self.vol_window})"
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

    def _is_flush(self, history: List[Candle], current_hour: int) -> bool:
        need = self.lookback + self.vol_window + 1
        grid = list(range(current_hour - need, current_hour + 1))  # incl. now
        dc = self._hourly_closes(history)
        if any(h not in dc for h in grid):
            return False
        px = np.array([dc[h] for h in grid], dtype=float)
        if np.any(px <= 0):
            return False
        logr = np.diff(np.log(px))
        if logr.size < self.vol_window:
            return False
        sigma_h = float(np.std(logr[-self.vol_window:]))
        if sigma_h <= 0.0:
            return False
        sigma_lb = sigma_h * np.sqrt(self.lookback)
        cum = float(np.log(px[-1] / px[-1 - self.lookback]))
        return cum <= -self.k * sigma_lb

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

        seq = list(history) + [candle]
        if not self._is_flush(seq, current_hour=hour):
            return Signal.HOLD

        price = candle.close
        equity = ctx.account.equity
        if price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = self.gross_frac * equity
        ctx.market_order(self.PRIMARY, Side.LONG, notional / price)
        self._hold_until = hour + self.hold - 1
        return Signal.HOLD
