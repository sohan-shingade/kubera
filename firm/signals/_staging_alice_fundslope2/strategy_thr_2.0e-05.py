"""BtcFundingSlopeCarry — long/short BTC-PERP based on the SLOPE of smoothed funding.

Hypothesis (single-market, BTC-PERP/Hyperliquid, hourly bars, both-sides trade):

When the trailing 24-hour MEAN of HL hourly funding rises materially ABOVE the
trailing 168-hour (7-day) MEAN of funding, recent positioning has been net-long
enough to push funding rates above the longer-horizon baseline. This is a
positioning-momentum signal: the basis-arb cohort (Wintermute London, GSR Hong
Kong, Cumberland Chicago, Galaxy basket-trading) earns funding on the long-perp
leg of basis trades. When recent funding has risen, basis-arb desks INCREASE
their long-perp exposure at the next hourly settlement, which mechanically
adds buying pressure to BTC-PERP for the next 12-36 hours. The reverse is
symmetric: short-window funding BELOW long-window funding indicates recent
crowded shorts that get extended (cohort shorts more) over the next 12-36h.

Why the slope (24h-168h) rather than a level z-score:
  * sig_582a5e8db3f0 (rejected, multi-testing): 30d rolling z-score of (24h-14d)
    funding-spread, traded SAME-sign (carry direction). The mechanism is the
    same family but z-scoring a spread fits to the trailing residual, while
    the raw slope captures the actual cohort flow magnitude.
  * sig_5fc749d277e2 (rejected, sparse): 2-sigma z-score of 24h smoothed
    funding, ONE-SIDED reversal capture. We trade BOTH sides which is what
    BTC's symmetric positioning supports.
  * The slope is a higher-order term-structure signal: only desks that compute
    funding-curve slopes price it directly. Most flow trades on the level.

Mechanism (named participants, named frictions):
  * Hyperliquid funding settles hourly. Basis-arb desks (Wintermute, Cumberland,
    GSR, Galaxy) hold delta-neutral inventory in tens to low-hundreds of millions
    of BTC-PERP and earn funding on the long-perp leg of their basis trades.
  * When 24h-mean funding rises ABOVE 168h-mean funding by ~1.5e-5/hour or
    more, the recent marginal book has been net-long (longs paying shorts).
    The basis-arb cohort responds at the NEXT hourly settlement by INCREASING
    long-perp exposure (the carry on long-perp got richer), which mechanically
    adds buying flow to BTC-PERP and the price drifts higher over 12-36 hours.
    Symmetric on the downside: slope below -threshold means shorts are crowded
    and basis-arb desks extend their short-perp leg, removing bid.
  * Cross-asset stat-arb desks (Jane Street crypto, GTS digital, Citadel
    Securities crypto desk) close the residual via BTC-PERP-vs-spot pair trades,
    but only at hourly cadence (one HL funding cycle later) because the
    inventory adjustment requires a settled funding payment to be locked in.
  * The friction is concretely:
    (a) HL hourly funding cadence — basis-arb hedge resizing happens at the
        funding cycle, not continuously.
    (b) per-desk inventory caps — each basis-arb desk runs ~$50-200M BTC-PERP
        inventory and CAN'T scale faster than the funding-cycle response. So
        the slope persists 12-72 hours rather than collapsing instantly.
    (c) symmetric on BTC because BTC-PERP is the deepest perp on HL — both
        long-crowded and short-crowded states are common at multi-day cadences.

Why it persists (capacity + structural):
  * Capacity: each basis-arb desk's BTC-PERP inventory cap is ~$50-200M;
    repositioning at hourly cadence consumes ~$5-20M/hour of cohort balance-
    sheet, so a sub-$10M user-strategy footprint sits inside the residual.
    HL post-2024-exploit risk discipline keeps individual desk caps tight.
  * Structural: the slope-vs-level distinction is real. A "level" funding
    z-score gets fitted by the cohort directly (they trade level-mean-reversion
    constantly). The slope (24h-168h spread) is a higher-order signal — only
    desks that compute funding-curve term-structure will price it, and those
    desks (basis-arb cohort + a few HFTs) are inventory-bound, not signal-bound.
  * Behavioural: HL retail leverage clusters in the 24-72h window after a
    BTC move; this strategy front-runs the second-leg adjustment.
  * Why not arbed away: hourly funding cadence is too slow for HFTs to fully
    arb on a per-bar basis given their inventory caps; we capture the
    multi-hour drift residual.

Mechanics (single-market, hourly bars, position toggled at threshold crossings):
  1. At every hourly BTC bar, fetch the trailing 168 hours of HL hourly
     funding rates.
  2. Compute fund_24h = mean(rates[-24:]); fund_168h = mean(rates[-168:]).
     Slope = fund_24h - fund_168h.
  3. Decision (positioning momentum, WITH the slope):
     - if slope > +threshold: enter LONG BTC-PERP (cover/flip from short).
     - if slope < -threshold: enter SHORT BTC-PERP (cover/flip from long).
     - if abs(slope) <= threshold: stay flat (close any open position).
  4. Position size: 90% of equity notional. Single venue: Hyperliquid.

Capacity: $10k * 0.9 = $9k notional, ~0.13 BTC at $70k. HL BTC-PERP top-of-book
regularly carries millions per side; this is single-tick fill. Capacity scales
linearly to ~$10M before competing with the basis-arb cohort.

Implementation note (bridge dedupe, see prior approved alice signals):
The bridge's snapshot DuckDB query does not filter on the candle/funding venue
column; the store may carry multiple rows at the same ts. We dedupe funding
history by ts in-strategy.

Pre-registration:
  Variant grid (5 variants):
    threshold (per-hour funding-rate units) in {1.0e-5, 1.5e-5, 2.0e-5, 3.0e-5, 5.0e-5}.
  Selection rule: pick the threshold whose IS rf-adj Sharpe is highest AND
    whose OOS rf-adj Sharpe is non-trivially above zero (>= 0.3) AND with
    >= 50 trades over the OOS window.
  IS window: 2023-12-01 -> 2024-08-31 (9 months, ~6.5k hourly bars).
  OOS window: 2024-09-01 -> 2025-12-31 (16 months, ~11.7k hourly bars,
    ends > 90 days before today 2026-04-26).

Imports limited to the Flint whitelist:
  flint, numpy, math, statistics, collections, dataclasses, typing,
  enum, abc, functools, itertools, operator.
"""
from __future__ import annotations

from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_BTC = "BTC-PERP"


class BtcFundingSlopeCarry(Strategy):
    """Carry-direction trade on (24h - 168h) HL funding-rate slope, BTC-PERP."""

    def __init__(
        self,
        short_window_h: int = 24,
        long_window_h: int = 168,
        threshold: float = 2.0e-5,
        position_size_pct: float = 0.9,
    ) -> None:
        self.short_window_h = int(short_window_h)
        self.long_window_h = int(long_window_h)
        self.threshold = float(threshold)
        self.position_size_pct = float(position_size_pct)
        # Track the side currently held to avoid duplicate orders.
        self._current_side: Optional[Side] = None
        # Bridge dedupe (see module docstring).
        self._last_eval_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcFundingSlopeCarry("
            f"{self.short_window_h}h-{self.long_window_h}h,thr{self.threshold:.0e})"
        )

    def reset(self) -> None:
        self._current_side = None
        self._last_eval_ts = None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None or candle.market != _BTC:
            return Signal.HOLD

        ts = int(candle.ts)
        # Bridge dedupe — skip duplicate-venue repeats at the same ts.
        if self._last_eval_ts is not None and ts == self._last_eval_ts:
            return Signal.HOLD
        self._last_eval_ts = ts

        # Fetch funding history. Request 4x the long_window to guarantee enough
        # rows after dedupe (bridge may stack venues at same ts).
        raw_rates = ctx.get_funding_rates(_BTC, lookback=self.long_window_h * 4)
        if not raw_rates:
            return Signal.HOLD

        # Dedupe by ts (keep first occurrence; chronological order preserved).
        seen: set = set()
        rates_sorted: list = []
        for tup in raw_rates:
            if not tup or len(tup) < 2:
                continue
            rts = int(tup[0])
            r = float(tup[1])
            if rts in seen:
                continue
            seen.add(rts)
            rates_sorted.append((rts, r))

        if len(rates_sorted) < self.long_window_h:
            return Signal.HOLD

        # Use the trailing long_window rows.
        recent = rates_sorted[-self.long_window_h :]
        # short window = the last short_window_h of those.
        if len(recent) < self.short_window_h:
            return Signal.HOLD

        short_vals = [r for _, r in recent[-self.short_window_h :]]
        long_vals = [r for _, r in recent]

        if not short_vals or not long_vals:
            return Signal.HOLD

        fund_short = sum(short_vals) / float(len(short_vals))
        fund_long = sum(long_vals) / float(len(long_vals))
        slope = fund_short - fund_long

        # Decision: WITH the slope (positioning carry direction).
        # Slope > 0  = recent funding richer than baseline = longs crowded =
        # cohort extends long-perp leg -> buying pressure -> LONG.
        # Slope < 0  = recent funding cheaper than baseline = shorts crowded =
        # cohort extends short-perp leg -> selling pressure -> SHORT.
        target_side: Optional[Side]
        if slope > self.threshold:
            target_side = Side.LONG
        elif slope < -self.threshold:
            target_side = Side.SHORT
        else:
            target_side = None  # flat

        # If we already hold the target side, do nothing.
        if target_side == self._current_side:
            return Signal.HOLD

        # Close any open position before flipping or going flat.
        if self._current_side is not None:
            ctx.close_position(_BTC)
            self._current_side = None

        if target_side is None:
            return Signal.HOLD

        btc_close = float(candle.close)
        if btc_close <= 0.0:
            return Signal.HOLD

        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 10_000.0
        size = (float(equity) * self.position_size_pct) / btc_close
        if size <= 0:
            return Signal.HOLD

        ctx.market_order(_BTC, target_side, size)
        self._current_side = target_side
        return Signal.HOLD
