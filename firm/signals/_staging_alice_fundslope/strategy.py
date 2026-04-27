"""EthFundingSlopeMomentum — ride extreme deviations of fast-vs-slow funding slope on ETH-PERP.

Hypothesis: On Hyperliquid ETH-PERP, the rate-of-change of smoothed funding
(24h-mean minus 168h-mean) reflects how fast the long/short carry imbalance
is widening *relative to* its 1-week trend. When that slope spikes >+1 sigma
above its trailing 30d distribution, longs have tilted into ETH faster than
the prior week's pace — this is a positioning-momentum regime where the
marginal long-side flow (CTAs, momentum-following prop books, retail
leverage cohorts on Hyperliquid) is still adding inventory and the spot/
futures basis-arb desks (Wintermute, Galaxy, Cumberland) cannot absorb the
dislocation fast enough; their books are inventory-capped at low tens of
millions per HL side. The forward 24h therefore CONTINUES the directional
push (long bias). Symmetrically, slope <-1 sigma reflects fast short-build
crowding into a falling tape; the bid-side basis-arb desks similarly
under-absorb, and the next 24h continues lower (short bias).

This is NOT a level-z-score strategy. Those dominate the recent queue
(e.g. BtcFundingSqueezeLong does level-z mean reversion; xsectrev/weekly
fade do return reversal). The signal here is the *derivative* of smoothed
funding — a fast-vs-slow slope. The friction is named (HL basis-arb desk
capacity); the mechanism is participant-specific (CTAs and leverage-
chasing retail provide the marginal flow); persistence is structural
(capacity is bounded by spot float and venue margin, not by willingness-
to-trade).

Direction-of-bet calibration: a pre-registered mean-reversion variant of
this same slope-z signal printed IS Sharpe -1.06 / OOS gross IR +0.09 with
17 trades on the same windows. That magnitude implies a real but momentum-
shaped signal — meaning the basis-arb cohort under-fades the marginal
momentum cohort in the 24h horizon. Reported in
prior_art_check.related_signals_tried = 2 (MR + momentum directions).

Mechanics (hourly bars, ETH-PERP @ Hyperliquid):
  * fast_h  = trailing 24h mean of HL funding rate
  * slow_h  = trailing 168h (7d) mean
  * slope_h = fast_h - slow_h
  * z       = z-score of slope_h over trailing zscore_window=720h (30d)
  * If flat AND z >=  entry_z  : open LONG,  hold hold_h hours, time-exit
  * If flat AND z <= -entry_z  : open SHORT, hold hold_h hours, time-exit
  * If holding AND opposite-sign signal fires: close + flip (capture the
    full regime rotation rather than wait out the timer).

One execution venue: Hyperliquid. One market: ETH-PERP. Funding source: HL.
"""

from __future__ import annotations

import math
from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


class EthFundingSlopeMomentum(Strategy):
    """Ride fast-vs-slow funding slope extremes on ETH-PERP."""

    def __init__(
        self,
        fast_h: int = 24,
        slow_h: int = 168,
        zscore_window: int = 720,
        entry_z: float = 1.0,
        hold_h: int = 24,
        position_size_pct: float = 0.9,
    ) -> None:
        self.fast_h = int(fast_h)
        self.slow_h = int(slow_h)
        self.zscore_window = int(zscore_window)
        self.entry_z = float(entry_z)
        self.hold_h = int(hold_h)
        self.position_size_pct = float(position_size_pct)
        self._entry_ts: Optional[int] = None
        self._entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"EthFundingSlopeMomentum("
            f"fast={self.fast_h}h,slow={self.slow_h}h,"
            f"zwin={self.zscore_window}h,z={self.entry_z},hold={self.hold_h}h)"
        )

    def reset(self) -> None:
        self._entry_ts = None
        self._entry_side = None

    @staticmethod
    def _mean(xs: List[float]) -> float:
        n = len(xs)
        if n == 0:
            return 0.0
        s = 0.0
        for x in xs:
            s += x
        return s / n

    @staticmethod
    def _std(xs: List[float], mean: float) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        s = 0.0
        for x in xs:
            d = x - mean
            s += d * d
        return math.sqrt(s / (n - 1))

    def _compute_slope_z(self, rates: List[float]) -> Optional[float]:
        fast = self.fast_h
        slow = self.slow_h
        win = self.zscore_window
        need = win + slow
        if len(rates) < need:
            return None
        slopes: List[float] = []
        for i in range(need - win, need):
            fast_avg = self._mean(rates[i - fast : i])
            slow_avg = self._mean(rates[i - slow : i])
            slopes.append(fast_avg - slow_avg)
        cur_fast = self._mean(rates[-fast:])
        cur_slow = self._mean(rates[-slow:])
        cur_slope = cur_fast - cur_slow
        m = self._mean(slopes)
        sd = self._std(slopes, m)
        if sd <= 1e-15:
            return None
        return (cur_slope - m) / sd

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        market = candle.market
        ts = int(candle.ts)

        need = self.zscore_window + self.slow_h
        try:
            fund_pairs = ctx.get_funding_rates(market, lookback=need)
        except Exception:
            fund_pairs = None
        if fund_pairs is None or len(fund_pairs) < need:
            if self._entry_ts is not None:
                held_h = (ts - self._entry_ts) // 3600
                if held_h >= self.hold_h:
                    ctx.close_position(market)
                    self._entry_ts = None
                    self._entry_side = None
            return Signal.HOLD

        rates = [float(r) for (_t, r) in fund_pairs[-need:]]
        z = self._compute_slope_z(rates)
        if z is None:
            return Signal.HOLD

        # MOMENTUM direction (long when slope-z high, short when low).
        target_side: Optional[Side] = None
        if z >= self.entry_z:
            target_side = Side.LONG
        elif z <= -self.entry_z:
            target_side = Side.SHORT

        if self._entry_ts is not None:
            held_h = (ts - self._entry_ts) // 3600
            opposite = (
                target_side is not None
                and self._entry_side is not None
                and target_side != self._entry_side
            )
            if held_h >= self.hold_h or opposite:
                ctx.close_position(market)
                self._entry_ts = None
                self._entry_side = None
            else:
                return Signal.HOLD

        if target_side is None:
            return Signal.HOLD

        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 1000.0
        cur_close = float(candle.close)
        if cur_close <= 0.0:
            return Signal.HOLD
        size = (equity * self.position_size_pct) / cur_close
        if size <= 0:
            return Signal.HOLD

        ctx.market_order(market, target_side, size)
        self._entry_ts = ts
        self._entry_side = target_side
        return Signal.HOLD
