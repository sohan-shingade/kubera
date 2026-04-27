"""EthBtcRatioMeanRev — short-horizon mean-reversion of log(ETH/BTC) on Hyperliquid.

Hypothesis: the log price ratio of ETH-PERP / BTC-PERP on Hyperliquid mean-
reverts at a 24-120h horizon. When the current 1h log-ratio prints far above
(|z| >= 2.5) its trailing 240h baseline (the baseline window intentionally
LAGGED by 24h so the dislocation does not contaminate its own
normalization), transient cross-asset flow (typically a single ETH-side
catalyst — an L2 upgrade headline, an ETH-ETF flow print, a single-name
liquidation cascade in one leg but not the other) has driven the pair-
spread several sigma off its weekly equilibrium. The dislocation closes
within 1-5 days as macro rebalance desks (ETF AP cohorts running BTC-vs-
ETH inventory, cross-asset stat-arb desks, HL internal market makers)
re-mark cross-pair weights to target. Trade against the deviation: SHORT
the rich leg + LONG the cheap leg, dollar-equal on Hyperliquid.

Mechanism (named participants, named frictions):
  * ETF AP desks (BlackRock IBIT / Bitwise BITB / Grayscale ETHE / Galaxy
    ETHE-creation) carry combined BTC-vs-ETH inventory of hundreds of
    millions but rebalance on a daily-T+1 cadence. A transient ETH-specific
    flow shock (e.g. an Ethereum L2 upgrade or single-day ETHE outflow
    surprise) dislocates the perp-perp spread within minutes; the AP cohort
    closes it over the next 24-72h as their next-day NAV-rebalance prints.
  * Cross-asset stat-arb desks (Jane Street crypto, GTS digital, Citadel
    Securities crypto, Wintermute pair-book) trade the BTC-ETH spread as a
    synthetic and explicitly cap their single-bar perp-leg size at low-tens
    of millions to avoid being the marginal price-setter on the alt leg.
    That self-imposed capacity cap means a 2.5-sigma dislocation needs 1-5
    days to close at their working size.
  * Hyperliquid HLP / passive vault internalization: the HL passive book
    holds inventory in both legs and mean-reverts toward a near-zero
    cross-pair beta over a multi-day window, which mechanically supplies
    liquidity to the trade as the spread converges.
  * Window choice: 240h (10 days) is the trailing-baseline normalization
    horizon — long enough to span a full BTC dominance cycle but short
    enough to adapt to secular drift in the ETH-vs-BTC ratio (ETH/BTC has
    had multi-month regime shifts; a longer window would mis-classify
    drift as a tradable deviation). The baseline is LAGGED by 24h to
    prevent the dislocation from contaminating its own mean (a standard
    pair-trading hygiene step — without the lag, when z hits 2.5 the
    rolling mean has already absorbed half the move and the signal is
    weaker than it should be). Threshold 2.5 sigma is the magnitude
    filter: 1-2 sigma deviations are noise; 2.5-sigma is far enough into
    the tail that a cohort-flow event is the most-likely explanation,
    and reduces trade frequency to keep turnover below ~80x/yr.

Why it persists (capacity + behavioural):
  * Capacity: ETF AP desks run cross-pair inventory at hundreds-of-millions
    per desk, but their REBALANCE per day is bounded at low-tens of
    millions per desk by their internal risk limits. A single 2.5-sigma
    dislocation often exceeds one desk's daily rebalance size, so multiple
    days of working flow are required to close it. Strategy sizing at
    $5M total exposure sits comfortably inside that capacity band.
  * Behavioural: retail leverage on Hyperliquid concentrates in the
    "winning" leg of a recent move (FOMO into ETH after an upgrade
    headline; FOMO into BTC after an ETF inflow print). That retail layer
    extends the dislocation past where institutional flow alone would have
    closed it, giving the mean-reversion signal its harvestable edge.

Execution: both legs land on Hyperliquid (universe.venues = [hyperliquid]).
The pair is ETH-PERP + BTC-PERP, dollar-equal at 45% of equity per leg
(gross 90%, inside max_position_size=0.95). Hold until z crosses 0.4 in
absolute value (early exit on convergence) OR 120h timer expires (stale-
position kill); whichever first. Re-evaluate only when flat — no
overlapping entries.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_SECS_PER_HOUR = 3600


class EthBtcRatioMeanRev(Strategy):
    """Mean-revert log(ETH/BTC) on Hyperliquid: SHORT rich leg + LONG cheap leg."""

    PRIMARY: str = "ETH-PERP"
    HEDGE: str = "BTC-PERP"

    def __init__(
        self,
        z_window_h: int = 240,
        z_lag_h: int = 24,
        z_entry: float = 2.5,
        z_exit: float = 0.4,
        hold_h_max: int = 120,
        leg_size_pct: float = 0.45,
    ) -> None:
        self.z_window_h = int(z_window_h)
        self.z_lag_h = int(z_lag_h)
        self.z_entry = float(z_entry)
        self.z_exit = float(z_exit)
        self.hold_h_max = int(hold_h_max)
        self.leg_size_pct = float(leg_size_pct)
        self._ratio_hist: List[float] = []
        self._eth_long_btc_short: Optional[bool] = None
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"EthBtcRatioMeanRev("
            f"zw={self.z_window_h}h,lag={self.z_lag_h}h,"
            f"ze={self.z_entry},zx={self.z_exit},h{self.hold_h_max}h)"
        )

    def reset(self) -> None:
        self._ratio_hist = []
        self._eth_long_btc_short = None
        self._entry_ts = None

    def _close_pair(self, ctx: object) -> None:
        ctx.close_position(self.PRIMARY)
        ctx.close_position(self.HEDGE)
        self._eth_long_btc_short = None
        self._entry_ts = None

    def _has_position(self, ctx: object) -> bool:
        for p in ctx.positions:
            if p.market in (self.PRIMARY, self.HEDGE) and abs(p.size) > 1e-12:
                return True
        return False

    def _z_lagged(self, current_ratio: float) -> Optional[float]:
        """Z-score current_ratio against trailing window, EXCLUDING the
        most-recent z_lag_h bars from the baseline. Returns None if not
        enough history to support both the lag and the window.
        """
        needed = self.z_window_h + self.z_lag_h
        if len(self._ratio_hist) < needed:
            return None
        end_idx = len(self._ratio_hist) - self.z_lag_h
        start_idx = end_idx - self.z_window_h
        if start_idx < 0:
            return None
        baseline = self._ratio_hist[start_idx:end_idx]
        arr = np.asarray(baseline, dtype=float)
        mu = float(np.mean(arr))
        sd = float(np.std(arr))
        if sd < 1e-12:
            return None
        return (current_ratio - mu) / sd

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        get_candles = getattr(ctx, "get_candles", None)
        if get_candles is None:
            return Signal.HOLD

        eth_hist = get_candles(self.PRIMARY, lookback=2)
        btc_hist = get_candles(self.HEDGE, lookback=2)
        if not eth_hist or not btc_hist:
            return Signal.HOLD
        eth_close = float(eth_hist[-1].close)
        btc_close = float(btc_hist[-1].close)
        if eth_close <= 0.0 or btc_close <= 0.0:
            return Signal.HOLD

        ratio = float(np.log(eth_close / btc_close))
        self._ratio_hist.append(ratio)
        cap = self.z_window_h + self.z_lag_h + 8
        if len(self._ratio_hist) > cap:
            self._ratio_hist = self._ratio_hist[-cap:]

        ts = int(candle.ts)

        # Manage existing pair: convergence exit OR time-stop.
        if self._has_position(ctx) and self._entry_ts is not None:
            elapsed_h = (ts - self._entry_ts) // _SECS_PER_HOUR
            z = self._z_lagged(ratio)
            if z is not None and abs(z) <= self.z_exit:
                self._close_pair(ctx)
                return Signal.HOLD
            if elapsed_h >= self.hold_h_max:
                self._close_pair(ctx)
            return Signal.HOLD

        # Flat: enter only on extreme z.
        z = self._z_lagged(ratio)
        if z is None or abs(z) < self.z_entry:
            return Signal.HOLD

        equity = float(getattr(ctx.account, "equity", 0.0) or 0.0)
        if equity <= 0:
            return Signal.HOLD

        leg_notional = self.leg_size_pct * equity
        eth_size = leg_notional / eth_close
        btc_size = leg_notional / btc_close
        if eth_size <= 0 or btc_size <= 0:
            return Signal.HOLD

        # z > 0  -> ETH rich vs BTC -> SHORT ETH + LONG BTC.
        # z < 0  -> ETH cheap vs BTC -> LONG ETH + SHORT BTC.
        if z > 0:
            ctx.market_order(self.PRIMARY, Side.SHORT, eth_size)
            ctx.market_order(self.HEDGE, Side.LONG, btc_size)
            self._eth_long_btc_short = False
        else:
            ctx.market_order(self.PRIMARY, Side.LONG, eth_size)
            ctx.market_order(self.HEDGE, Side.SHORT, btc_size)
            self._eth_long_btc_short = True
        self._entry_ts = ts
        return Signal.HOLD
