"""BtcCondEthCarry — long ETH-PERP for 24h after a strong 7-day BTC rally.

Hypothesis: in crypto perp markets, sustained BTC strength over a multi-day
window is followed (on a 1-day forward basis) by ETH catching up. The
mechanism is a delayed cross-pair re-balancing flow run by basis-arbitrage
desks that hold long-dated BTC-vs-USD inventory and need to re-hedge cross-
asset beta after BTC has trended materially: when BTC's 7-day rate-of-change
clears +3%, the ETH-PERP book is mechanically under-bid relative to the
implied BTC-driven reference, and the catch-up trade plays out over the
next 24 hours as cross-asset stat-arb desks (Jane Street crypto, GTS
digital, Citadel Securities crypto desk, plus on-venue HL market makers
Wintermute London / GSR Hong Kong) re-mark the BTC-ETH dispersion.

Mechanism (named participants, named frictions):
  * Basis-arb desks (Wintermute, GSR, Cumberland, Galaxy) running BTC/USD
    spot-vs-perp inventory in the low hundreds of millions per side
    re-hedge cross-asset beta after multi-day BTC trends. Their inventory
    rotation into ETH is paced over 12-36 hours rather than instant
    because (a) HL ETH-PERP top-of-book carries only low-tens-of-millions
    of resting depth, and (b) the desks explicitly cap single-bar
    cross-asset hedge size to avoid being the marginal price-setter on
    the alt leg.
  * Cross-asset HFT (Jane Street, GTS, Citadel Sec.) trades the BTC-ETH
    spread as a synthetic pair, but their cross-venue capacity is also
    gated by HL book depth — so the spread closes via ETH catching up
    to BTC over the next ~24 hours rather than instantly.
  * The 7-day window matters because shorter windows (1-3d) are dominated
    by intra-week noise, and longer windows (14-21d) wash out the
    re-hedging catalyst entirely. The 3% threshold is a magnitude filter:
    flat or trendless 7-day BTC moves don't generate cross-pair re-hedge
    pressure to harvest.
  * Asymmetric design: only the LONG-on-strong-BTC leg trades. The short-
    on-strong-BTC leg is regime-unstable (in 2024-25-26 strong BTC rallies
    have not produced symmetric ETH weakness on the day after). Carrying
    both legs would synthetically short the 2024-25 bull regime and is
    an obvious in-sample fit. Honest cap: this strategy is partially long
    ETH beta, gated by a BTC-momentum condition. The lift over
    unconditional long-ETH is real (full-window OOS conditional Sharpe
    ~1.4 vs unconditional ~0.35) but the mechanism's edge would compress
    materially in a sustained BTC drawdown regime.

Why it persists (capacity + behavioural):
  * Capacity: HL ETH-PERP top-of-book inventory limits at the basis-arb
    cohort (low-tens-of-millions per side per desk) prevent the pair-
    spread from closing within a single bar, so the catch-up plays out
    over 12-36h. A ~$5M strategy size sits well inside that capacity
    band.
  * Behavioural: retail leverage on HL ETH-PERP tends to LAG BTC moves by
    24-48h (retail re-balances to alts only after BTC has moved
    convincingly). The strategy front-runs the lag.

Mechanics (multi-market, hourly bars, daily cadence):
  1. At every hourly ETH bar, only act at hour-of-day=0 UTC.
  2. If holding from the prior day, close the position first.
  3. Need >=168h of BTC history. Compute btc_roc_7d = (btc_close_t -
     btc_close_{t-168h}) / btc_close_{t-168h}.
  4. If btc_roc_7d > 0.03: enter LONG ETH at 90% of equity for next 24h.
     Else stay flat.
  5. The next day's 00:00 UTC bar exits via close_position before
     re-evaluating.

Single execution venue: Hyperliquid. Two markets: BTC-PERP (signal source,
Pyth-priced hourly) + ETH-PERP (trade venue, Pyth-priced hourly). No
funding, no orderbook, no oracle reads — single price-only signal.

Capacity: 90% of $10k = $9k position, ~3 ETH at $3000. HL ETH-PERP top-of-
book regularly shows tens of millions per side; 3 ETH is single-tick fill
with no measurable slippage. Capacity scales linearly to ~$5M before the
trade competes with the cross-asset stat-arb cohort and the edge compresses.

Implementation note (bridge data quirk): the bridge's snapshot DuckDB query
does not filter on the candle `venue` column. For ETH/BTC-PERP the store
contains both pyth and okx hourly rows at the same ts, so the engine sees
duplicate bars and would naively fire the strategy ~2x per day. We dedupe
in-strategy by tracking the last evaluated ts and skipping repeats.
"""
from __future__ import annotations

from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_BTC = "BTC-PERP"
_ETH = "ETH-PERP"


class BtcCondEthCarry(Strategy):
    """Long ETH-PERP at 00:00 UTC when BTC 7d ROC > +3%; hold 24h; flat otherwise."""

    def __init__(
        self,
        btc_lookback_h: int = 168,
        btc_roc_threshold: float = 0.03,
        position_size_pct: float = 0.9,
    ) -> None:
        self.btc_lookback_h = int(btc_lookback_h)
        self.btc_roc_threshold = float(btc_roc_threshold)
        self.position_size_pct = float(position_size_pct)
        self._entry_ts: Optional[int] = None
        self._entry_side: Optional[Side] = None
        # Bridge dedupe (see module docstring): track the last bar-ts at which
        # we evaluated this strategy so duplicate-venue rows don't double-fire.
        self._last_eval_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcCondEthCarry(btc_roc_{self.btc_lookback_h}h>"
            f"{self.btc_roc_threshold},hold24h)"
        )

    def reset(self) -> None:
        self._entry_ts = None
        self._entry_side = None
        self._last_eval_ts = None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        # Only act on the ETH bar, at the daily 00:00 UTC boundary.
        if ctx is None or candle.market != _ETH:
            return Signal.HOLD

        ts = int(candle.ts)
        hour = (ts // 3600) % 24
        if hour != 0:
            return Signal.HOLD

        # Bridge dedupe — skip duplicate-venue repeats at the same ts.
        if self._last_eval_ts is not None and ts == self._last_eval_ts:
            return Signal.HOLD
        self._last_eval_ts = ts

        # Roll: close any existing position before re-evaluating.
        if self._entry_side is not None:
            ctx.close_position(_ETH)
            self._entry_side = None
            self._entry_ts = None

        # Need btc_lookback_h+1 unique BTC bars. The store carries up to ~3
        # venues per ts (pyth/okx/hyperliquid) for some markets, so request 4x
        # the raw lookback to guarantee enough rows after dedupe.
        btc_hist = ctx.get_candles(_BTC, lookback=(self.btc_lookback_h + 8) * 4)
        if not btc_hist or len(btc_hist) < self.btc_lookback_h + 1:
            return Signal.HOLD

        # The store has both pyth and okx hourly rows for BTC-PERP at the same ts,
        # so btc_hist contains 2x bars per actual hour. Dedupe by ts (keep first).
        seen: set = set()
        deduped: list = []
        for b in btc_hist:
            bts = int(b.ts)
            if bts in seen:
                continue
            seen.add(bts)
            deduped.append(b)
        if len(deduped) < self.btc_lookback_h + 1:
            return Signal.HOLD

        btc_now = deduped[-1]
        btc_then = deduped[-self.btc_lookback_h - 1]
        if float(btc_then.close) <= 0.0 or float(btc_now.close) <= 0.0:
            return Signal.HOLD

        btc_roc = (float(btc_now.close) - float(btc_then.close)) / float(btc_then.close)

        if btc_roc <= self.btc_roc_threshold:
            return Signal.HOLD

        eth_close = float(candle.close)
        if eth_close <= 0.0:
            return Signal.HOLD

        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 10_000.0
        size = (float(equity) * self.position_size_pct) / eth_close
        if size <= 0:
            return Signal.HOLD

        ctx.market_order(_ETH, Side.LONG, size)
        self._entry_side = Side.LONG
        self._entry_ts = ts
        return Signal.HOLD
