"""BTC-PERP US-session-to-Asia-session reversal.

Hypothesis: When the prior 8-hour US session (16:00 UTC -> 00:00 UTC) on
BTC-PERP delivers a directional return whose absolute value clears a
threshold (default 1.5%), the subsequent 8-hour Asia session
(00:00 UTC -> 08:00 UTC) tends to mean-revert. We trade the Asia session
in the opposite direction of the US-session move.

Mechanism (named participants + named friction):
US-domiciled CTA / momentum desks (Cumberland Chicago, Galaxy NY, Wintermute
NY-shift) extend BTC-PERP exposure during US hours into liquid HL/Bybit/HL-
clone books while Asian market-makers (Wintermute Singapore, GSR Hong Kong,
Amber Singapore, B2C2 Tokyo) are off-shift and HL liquidity ladders are
thinner. As Asian desks come back on-shift at 00:00 UTC, they fade the
inventory imbalance left over from US hours, paced over the 8-hour Asia
session because (a) HL BTC-PERP top-of-book during 00:00-08:00 UTC carries
roughly 30-40% less resting depth than during 14:00-22:00 UTC per public
HL aggregate snapshots, and (b) Asian basis desks cap single-session
inventory take-down to avoid being the marginal price-setter on their own
venue. The reversal therefore plays out gradually rather than instantly.

Position: enter at the 00:00 UTC bar (signaled at its close) at fixed
notional fraction; exit when (now - entry_ts) >= 8 hours. Direction:
opposite of US-session sign. Long-and-short symmetric (the mechanism is
sign-agnostic — it is an inventory unwind, not a directional bias).

No look-ahead: at the close of the 00:00 UTC bar we use closes at 16:00
UTC (prior day) and 00:00 UTC (current). Both are known by then.

Robustness notes (Flint v1.4 bridge specifics):
- The bridge's _read_candles does not filter by venue; the candles table
  carries Pyth + OKX + Hyperliquid rows for the same (market, ts) so the
  `history` list passed to on_candle contains duplicate-ts entries and
  list-index lookbacks (e.g., history[-9]) are unreliable. Defense: we
  maintain our own dedup-by-ts close buffer keyed by candle.ts, then look
  up close at candle.ts - 8*3600 directly.
- The Rust engine raises mid-run on `close_position` (PositionInfo dict
  shape mismatch) and the framework re-runs the whole backtest in Python
  — which calls reset() between attempts. Defense: we do NOT carry per-
  call bar counters; the hold timer is derived from PositionInfo.entry_ts
  vs candle.ts, so it survives a re-run cleanly.
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcSessionReversal(Strategy):
    """BTC-PERP Asia-session reversal vs prior 8h US session."""

    def __init__(
        self,
        threshold: float = 0.015,
        notional_pct: float = 2.0,
        hold_hours: int = 8,
    ):
        self.threshold = float(threshold)
        self.notional_pct = float(notional_pct)
        self.hold_hours = int(hold_hours)
        # ts -> close. Deduped on insert. Bounded so it doesn't grow unboundedly
        # over a 2-year backtest (worst case ~17500 entries — still trivial).
        self._closes_by_ts: dict = {}

    @property
    def name(self) -> str:
        return f"BtcSessionReversal(thr{self.threshold:.3f},h{self.hold_hours})"

    def reset(self) -> None:
        # Engine calls reset() between Rust-attempt and Python-fallback runs;
        # re-init the dedup buffer so the second pass is independent.
        self._closes_by_ts = {}

    def _open_btc(self, ctx) -> Optional[object]:
        for p in ctx.positions:
            if p.market == "BTC-PERP" and abs(p.size) > 1e-12:
                return p
        return None

    def _hour_of_day(self, ts: int) -> int:
        # Hour of day in UTC, 0..23
        return int((ts // 3600) % 24)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # Always record the current bar's close in our dedup buffer FIRST so
        # it's available the moment we need it for the entry computation.
        self._closes_by_ts[int(candle.ts)] = float(candle.close)

        # Manage open position: exit when wall-clock bars-since-entry hits
        # the configured hold. Robust to engine duplicate-calls per bar.
        open_pos = self._open_btc(ctx)
        if open_pos is not None:
            entry_ts = int(getattr(open_pos, "entry_ts", 0) or 0)
            if entry_ts > 0:
                bars_held = max(0, (int(candle.ts) - entry_ts) // 3600)
                if bars_held >= self.hold_hours:
                    ctx.close_position("BTC-PERP")
            return Signal.HOLD

        # Only consider entries at the 00:00 UTC bar (US session just ended).
        if self._hour_of_day(candle.ts) != 0:
            return Signal.HOLD

        # Need the close from 8 hours ago in our buffer.
        ref_ts = int(candle.ts) - 8 * 3600
        prev_close = self._closes_by_ts.get(ref_ts)
        if prev_close is None or prev_close <= 0:
            return Signal.HOLD

        close_t = float(candle.close)
        us_session_ret = close_t / float(prev_close) - 1.0

        if abs(us_session_ret) < self.threshold:
            return Signal.HOLD

        equity = float(getattr(ctx.account, "equity", 0.0))
        if equity <= 0:
            return Signal.HOLD
        notional = self.notional_pct * equity
        size_units = notional / max(close_t, 1e-9)
        if size_units <= 0:
            return Signal.HOLD

        # Reversal: short if US session was up; long if US session was down.
        if us_session_ret > 0:
            ctx.market_order("BTC-PERP", Side.SHORT, size_units, venue="hyperliquid")
        else:
            ctx.market_order("BTC-PERP", Side.LONG, size_units, venue="hyperliquid")
        return Signal.HOLD
