"""LinkFundingSlopeReversion — fade the (24h - 168h) HL funding-rate slope on LINK-PERP.

Single-market (LINK-PERP / Hyperliquid), hourly bars, both-sided, fixed-hold.

Mechanism (replication of the firm's approved SOL funding-slope edge, sig_solfundslp01,
out-of-market on LINK with a FULL 2.6-year both-halves split — addressing the short-window
concern flagged on the SOL submission):

When the trailing 24h MEAN of Hyperliquid hourly funding rises materially above its
trailing 168h (7-day) MEAN, the funding term-structure slope steepens — recent LINK-PERP
positioning has been crowded long. Delta-neutral basis-arb desks (Wintermute, Cumberland,
GSR, Galaxy) earn funding on the long-perp leg and expand the short-perp leg at the next
hourly settlement to harvest the rich carry, mechanically pressuring price back down over
the following day. Symmetric on the downside (crowded shorts -> revert up). Fade the slope.

Direction (REVERSION, AGAINST the slope):
  * slope = mean(f,24h) - mean(f,168h) > +thr  (longs crowded):  SHORT
  * slope < -thr                               (shorts crowded): LONG
Hold a FIXED max_hold_h hours, then re-evaluate from flat. No slope-against-held early
exit (early exit destroys the reversion premium — verified in research).

Why LINK specifically: LINK is a liquid mid-cap perp with a thin dedicated basis-arb
cohort relative to BTC/ETH (same friction the SOL edge relies on), so the funding-slope
dislocation is larger and slower to close than on the majors. BTC/ETH funding
term-structure is documented mined-out / sign-flipping.

Why it persists: capacity — per-desk LINK basis-arb inventory caps are small (sub-$10M
footprint sits inside the residual); behavioral — LINK retail leverage clusters and
over-crowds funding after directional moves. The slope is a higher-order term-structure
term only funding-curve desks price.

Bridge dedupe: the snapshot funding query does not filter the venue column; dedupe by ts.
Imports: flint, typing only (Flint whitelist).
"""
from __future__ import annotations

from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_LINK = "LINK-PERP"


class LinkFundingSlopeReversion(Strategy):
    """Fade LINK-PERP against the (24h - 168h) HL funding-rate slope, fixed hold."""

    def __init__(
        self,
        short_window_h: int = 24,
        long_window_h: int = 168,
        threshold: float = 1.0e-05,
        max_hold_h: int = 24,
        position_size_pct: float = 0.9,
    ) -> None:
        self.short_window_h = int(short_window_h)
        self.long_window_h = int(long_window_h)
        self.threshold = float(threshold)
        self.max_hold_h = int(max_hold_h)
        self.position_size_pct = float(position_size_pct)
        self._current_side: Optional[Side] = None
        self._entry_ts: Optional[int] = None
        self._last_eval_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"LinkFundingSlopeReversion("
            f"{self.short_window_h}h-{self.long_window_h}h,"
            f"thr{self.threshold:.0e},hold{self.max_hold_h}h)"
        )

    def reset(self) -> None:
        self._current_side = None
        self._entry_ts = None
        self._last_eval_ts = None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None or candle.market != _LINK:
            return Signal.HOLD

        ts = int(candle.ts)
        if self._last_eval_ts is not None and ts == self._last_eval_ts:
            return Signal.HOLD
        self._last_eval_ts = ts

        # Fixed-hold exit: close strictly at max_hold_h, no early exit.
        if self._current_side is not None:
            held_h = (ts - int(self._entry_ts or ts)) // 3600
            if held_h >= self.max_hold_h:
                ctx.close_position(_LINK)
                self._current_side = None
                self._entry_ts = None
                # fall through to allow a fresh entry this same bar
            else:
                return Signal.HOLD

        raw_rates = ctx.get_funding_rates(_LINK, lookback=self.long_window_h * 4)
        if not raw_rates:
            return Signal.HOLD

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

        recent = rates_sorted[-self.long_window_h :]
        short_vals = [r for _, r in recent[-self.short_window_h :]]
        long_vals = [r for _, r in recent]
        if len(short_vals) < self.short_window_h or not long_vals:
            return Signal.HOLD

        fund_short = sum(short_vals) / float(len(short_vals))
        fund_long = sum(long_vals) / float(len(long_vals))
        slope = fund_short - fund_long

        if slope > self.threshold:
            target_side: Optional[Side] = Side.SHORT
        elif slope < -self.threshold:
            target_side = Side.LONG
        else:
            return Signal.HOLD

        link_close = float(candle.close)
        if link_close <= 0.0:
            return Signal.HOLD
        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 10_000.0
        size = (float(equity) * self.position_size_pct) / link_close
        if size <= 0:
            return Signal.HOLD

        ctx.market_order(_LINK, target_side, size)
        self._current_side = target_side
        self._entry_ts = ts
        return Signal.HOLD
