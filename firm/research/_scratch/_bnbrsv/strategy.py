"""BNB regime timing on realized upside-semivariance share (RSV).

Single market: BNB-PERP. Each day, measure the upside-semivariance share of
the trailing 30 daily log-returns: RSV = sum(r_+^2) / sum(r^2). When recent
variance is dominated by UP moves (RSV high) the asset is in a healthy,
demand-led uptrend and tends to continue; when variance is dominated by DOWN
moves (RSV low) it is in a distribution/de-risking regime and tends to fall.
Go LONG above an upper RSV band, SHORT below a lower band, and HOLD the current
side in between (hysteresis) so the book is sticky and fills are deterministic.

Mechanism: BNB is the Binance exchange token with a quarterly auto-burn tied to
exchange revenue, so its float shrinks with usage and it carries a genuine
fundamental cash-flow anchor that pure-beta alts lack. That anchor makes its
trends self-reinforcing: holders who treat BNB as a yield/utility asset add on
up-variance days (fee discounts, launchpad allocations re-up) and capitulate on
down-variance days. The asymmetry of *which kind* of variance is realized —
not its magnitude — is therefore a cleaner regime read than total vol or beta.
Daily returns are aggregated in-strategy from the hourly feed so the construct
is identical under hourly re-runs.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BnbSemivarRegime(Strategy):
    """Long/short BNB by trailing upside-semivariance-share regime."""

    MARKET = "BNB-PERP"

    def __init__(
        self,
        window_days: int = 30,
        rsv_long: float = 0.55,
        rsv_short: float = 0.45,
        gross_frac: float = 0.80,
    ):
        self.window_days = window_days
        self.rsv_long = rsv_long
        self.rsv_short = rsv_short
        self.gross_frac = gross_frac
        self._target: Optional[str] = None  # "LONG" / "SHORT" / None

    @property
    def name(self) -> str:
        return (
            f"BnbSemivarRegime(w{self.window_days}d,"
            f"L{self.rsv_long:.2f}/S{self.rsv_short:.2f},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._target = None

    def _daily_closes(self, candles: List[Candle]) -> List[float]:
        by_day = {}
        for c in candles:
            by_day[c.ts // 86400] = c.close
        return [by_day[d] for d in sorted(by_day)]

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        need = self.window_days + 1
        lookback_hours = (need + 5) * 24
        candles = ctx.get_candles(self.MARKET, lookback=lookback_hours)
        if not candles:
            return Signal.HOLD
        closes = self._daily_closes(candles)
        if len(closes) < need:
            return Signal.HOLD

        arr = np.asarray(closes[-need:], dtype=float)
        if np.any(arr <= 0):
            return Signal.HOLD
        r = np.diff(np.log(arr))
        tot = float(np.dot(r, r))
        if tot <= 0:
            return Signal.HOLD
        up = float(np.dot(r[r > 0], r[r > 0]))
        rsv = up / tot

        # Hysteresis band -> sticky, deterministic regime state.
        if rsv > self.rsv_long:
            self._target = "LONG"
        elif rsv < self.rsv_short:
            self._target = "SHORT"
        # else: keep prior target

        if self._target is None:
            return Signal.HOLD

        want = Side.LONG if self._target == "LONG" else Side.SHORT
        price = candles[-1].close
        if price <= 0:
            return Signal.HOLD

        # Reconcile to a single full-notional position on the wanted side.
        on_right_side = False
        for pos in list(ctx.positions):
            if pos.market != self.MARKET:
                continue
            if pos.side != want:
                ctx.close_position(self.MARKET)
            else:
                on_right_side = True
        if not on_right_side:
            notional = self.gross_frac * ctx.account.equity
            ctx.market_order(self.MARKET, want, notional / price)

        return Signal.HOLD
