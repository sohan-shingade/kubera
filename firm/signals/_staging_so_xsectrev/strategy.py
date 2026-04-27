"""CrossSectionalThreeDayReversal — long worst / short best of {BTC, ETH, SOL}.

Hypothesis: weekly directional cohort imbalances in BTC-PERP, ETH-PERP and
SOL-PERP partially mean-revert at the 3-day horizon. The worst-performing
of the three over the trailing 72h is typically the one whose leveraged
longs got cleaned out via stop-cascade (forced sells push it past
informational fair value). The best-performing is the one whose momentum-
chasing cohort piled in (forced shorts cover, retail FOMO buys, and the
cohort runs past fair value). Going long the worst / short the best at
the next bar collects the relative reversion as both cohorts exhaust.

Why cross-sectional and not single-asset? The single-asset weekly fade
mixes idiosyncratic flow with macro beta — the residual is noisy and
sensitive to the macro regime (which is why our existing single-asset
weekly fade signals only marginally clear OOS). Ranking the three perps
against each other neutralizes the shared crypto-beta and leaves only
the relative-flow imbalance, which is the cleaner signal.

Mechanics:
  * At every Monday 00:00 UTC bar, fetch BTC, ETH, SOL trailing 72h returns.
  * Rank them. Long the worst (45% of equity), short the best (45%).
  * Hold for 72h. Close on the 72h-after bar before re-evaluating.

Multi-market, candle-only. Uses ctx.get_candles for the secondary markets.
Deployment ~42% of bars (in market 72/168 = 43% of the time given
non-overlapping 72h holds at weekly cadence). Turnover ~80x annualized
across both legs combined.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


# Unix epoch day 0 = 1970-01-01 (Thursday). Adding 3 makes Monday = 0.
_DOW_OFFSET_MONDAY_ZERO = 3


class CrossSectionalThreeDayReversal(Strategy):
    """At Monday 00:00 UTC: long the worst trailing-72h perp, short the best."""

    UNIVERSE_MARKETS: Tuple[str, ...] = ("BTC-PERP", "ETH-PERP", "SOL-PERP")

    def __init__(
        self,
        lookback_h: int = 72,
        hold_h: int = 72,
        leg_size_pct: float = 0.45,
    ) -> None:
        self.lookback_h = int(lookback_h)
        self.hold_h = int(hold_h)
        self.leg_size_pct = float(leg_size_pct)
        self._entry_ts: Optional[int] = None
        self._long_market: Optional[str] = None
        self._short_market: Optional[str] = None

    @property
    def name(self) -> str:
        return (
            f"XSectional3DayRev(lkb={self.lookback_h}h,"
            f"hold={self.hold_h}h)"
        )

    def reset(self) -> None:
        self._entry_ts = None
        self._long_market = None
        self._short_market = None

    def _close_pair(self, ctx: object) -> None:
        if self._long_market is not None:
            ctx.close_position(self._long_market)
        if self._short_market is not None:
            ctx.close_position(self._short_market)
        self._long_market = None
        self._short_market = None
        self._entry_ts = None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # The engine drives us off the primary market's bars. We don't care
        # which of the 3 is primary — we coordinate the pair from inside
        # one call by reading each market's history via ctx.get_candles.
        ts = int(candle.ts)

        # If we hold a pair, close it after `hold_h` hours.
        if self._entry_ts is not None:
            if ts - self._entry_ts >= self.hold_h * 3600:
                self._close_pair(ctx)
            else:
                return Signal.HOLD

        # Only enter at Monday 00:00 UTC.
        hour = (ts // 3600) % 24
        epoch_day = ts // 86400
        dow = (epoch_day + _DOW_OFFSET_MONDAY_ZERO) % 7
        if not (hour == 0 and dow == 0):
            return Signal.HOLD

        # Need lookback_h bars of history for each market.
        # Pull each market's candles via ctx.
        get_candles = getattr(ctx, "get_candles", None)
        if get_candles is None:
            return Signal.HOLD

        returns: List[Tuple[str, float]] = []
        for market in self.UNIVERSE_MARKETS:
            cs = get_candles(market, lookback=self.lookback_h + 1)
            if cs is None or len(cs) < self.lookback_h + 1:
                return Signal.HOLD
            past = float(cs[-self.lookback_h - 1].close)
            cur = float(cs[-1].close)
            if past <= 0.0 or cur <= 0.0:
                return Signal.HOLD
            ret = (cur - past) / past
            returns.append((market, ret))

        returns.sort(key=lambda x: x[1])
        worst_market, _ = returns[0]
        best_market, _ = returns[-1]
        if worst_market == best_market:
            return Signal.HOLD  # degenerate

        # Size each leg at leg_size_pct of equity, dollar-equal.
        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 1000.0

        # Look up current price for each leg from the latest candle in the
        # respective market's history, since candle.close only applies to primary.
        leg_prices: dict = {}
        for market in (worst_market, best_market):
            cs = get_candles(market, lookback=1)
            if cs is None or len(cs) < 1:
                return Signal.HOLD
            leg_prices[market] = float(cs[-1].close)

        long_size = (equity * self.leg_size_pct) / leg_prices[worst_market]
        short_size = (equity * self.leg_size_pct) / leg_prices[best_market]
        if long_size <= 0 or short_size <= 0:
            return Signal.HOLD

        ctx.market_order(worst_market, Side.LONG, long_size)
        ctx.market_order(best_market, Side.SHORT, short_size)
        self._long_market = worst_market
        self._short_market = best_market
        self._entry_ts = ts
        return Signal.HOLD
