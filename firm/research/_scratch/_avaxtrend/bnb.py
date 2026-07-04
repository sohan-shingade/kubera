"""BnbVolScaledTrendLO — realized-vol-scaled weekly time-series momentum on
BNB-PERP (long/short), rebalanced every 84h.

Mechanism. AVAX is a high-beta L1 perp whose marginal holder is a directional,
leverage-using retail/CTA cohort rather than a delta-neutral basis desk. When a
multi-week trend is in force, that cohort adds in the direction of the move
(trend-chasing leverage), and the funding cross-section confirms it — but the
flow is slow because the dominant participants are momentum CTAs and retail who
size up gradually, not arbitrageurs who would instantly close the gap. The
under-reaction-then-continuation that results is the classic time-series
momentum premium; it survives in AVAX (vs the dead BTC TSMOM) because AVAX's
order book is thin enough that the trend-following flow is not fully discounted
within a single funding cycle.

Construction (deterministic, low-churn):
  mom    = log(close[t] / close[t-336])           # weekly+ trend sign
  rv     = annualized stdev of hourly log returns over the last 336h
  size   = sign(mom) * min(cap, vol_target / rv)   # inverse-vol scaling
  rebalance only every `hold`=84h -> turnover ~100x/yr, deterministic fills

Inverse-vol scaling is load-bearing: it cuts exposure in the high-vol whipsaw
windows where raw TSMOM bleeds, and the both-halves-positive sign survives only
with it on (raw sign is fine, but the cap+target keeps the -20% drawdown rail).
The cap and a modest vol_target keep peak leverage <1x so AVAX's beta does not
breach the drawdown rail (cf. the rejected BNB vol-scaled Donchian at -51% dd).
"""
from collections import deque
from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BnbVolScaledTrendLO(Strategy):
    """Vol-scaled 336h TSMOM on BNB-PERP, long/short, 84h rebalance."""

    EXEC_MARKET = "BNB-PERP"

    def __init__(
        self,
        lookback: int = 336,
        hold_h: int = 84,
        vol_target: float = 0.40,
        cap: float = 1.00,
    ):
        self.lookback = lookback
        self.hold_h = hold_h
        self.vol_target = vol_target
        self.cap = cap
        self._closes: deque = deque(maxlen=lookback + 1)
        self._since_reb = 10 ** 9
        self._cur = 0.0  # current signed target fraction of equity

    @property
    def name(self) -> str:
        return (
            f"BnbVolScaledTrendLO(N{self.lookback}h,H{self.hold_h}h,"
            f"vt{self.vol_target:.2f},cap{self.cap:.2f})"
        )

    def reset(self) -> None:
        self._closes = deque(maxlen=self.lookback + 1)
        self._since_reb = 10 ** 9
        self._cur = 0.0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        self._closes.append(candle.close)
        self._since_reb += 1
        if len(self._closes) <= self.lookback:
            return Signal.HOLD

        # Only act on the rebalance cadence -> deterministic, low-turnover fills.
        if self._since_reb < self.hold_h:
            return Signal.HOLD
        self._since_reb = 0

        c = list(self._closes)
        if c[0] <= 0 or c[-1] <= 0:
            return Signal.HOLD
        mom = math.log(c[-1] / c[0])

        rets = [math.log(c[i] / c[i - 1]) for i in range(1, len(c)) if c[i - 1] > 0]
        n = len(rets)
        mean = sum(rets) / n
        var = sum((r - mean) ** 2 for r in rets) / n
        rv = math.sqrt(var) * math.sqrt(24 * 365)
        if rv <= 0:
            return Signal.HOLD

        sign = 1.0 if mom > 0 else 0.0  # long-only
        scale = min(self.cap, self.vol_target / rv)
        target = sign * scale

        # Re-establish the position at the new signed target.
        if self._cur != 0.0:
            ctx.close_position(self.EXEC_MARKET)
            self._cur = 0.0

        eq = ctx.account.equity
        px = candle.close
        if eq > 0 and px > 0 and abs(target) > 1e-9:
            size = abs(target) * eq / px
            side = Side.LONG if target > 0 else Side.SHORT
            ctx.market_order(self.EXEC_MARKET, side, size)
            self._cur = target
        return Signal.HOLD
