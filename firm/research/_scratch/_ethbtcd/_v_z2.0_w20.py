"""EthBtcDailyPairRev — daily dollar-neutral mean-reversion of log(ETH/BTC) on Hyperliquid.

Hypothesis: the DAILY log price ratio log(ETH-PERP / BTC-PERP) mean-reverts at a
2–8 day horizon. When today's log-ratio prints |z| >= z_entry against its trailing
`base_window_d`-day baseline (the baseline LAGGED by `lag_d` days so the dislocation
does not contaminate its own normalization), a transient cross-asset flow shock —
an ETH- or BTC-specific ETF-flow print, an L2/upgrade headline, a single-leg
liquidation cascade — has pushed the perp-perp spread several sigma off its multi-week
equilibrium. The dislocation closes over the following 2–8 days as ETF authorized-
participant desks (IBIT / BITB / ETHE / Galaxy), running combined BTC-vs-ETH inventory
on a daily-T+1 NAV-rebalance cadence, and capacity-capped cross-asset stat-arb pair-books
(Wintermute / Jane Street crypto) re-mark cross-pair weights to target. Trade against the
deviation: SHORT the rich leg + LONG the cheap leg, dollar-equal on Hyperliquid.

Mechanism (named participants / named frictions):
  * ETF AP desks carry hundreds-of-millions of cross-pair BTC-vs-ETH inventory but cap
    their per-day rebalance at low-tens-of-millions (internal risk limits). A single
    2-sigma daily dislocation can exceed one desk's daily working size, so multiple
    sessions of flow are needed to close it — that is the harvestable convergence window.
  * Cross-asset stat-arb desks trade BTC-ETH as a synthetic and self-cap single-bar
    perp-leg size to avoid being the marginal price-setter on the alt leg; the cap
    means a 2-sigma gap needs 2–8 days to close at their working size.
  * Hyperliquid HLP / passive vault internalization holds inventory in both legs and
    mean-reverts toward near-zero cross-pair beta, mechanically supplying liquidity to
    the convergence trade.
  * Daily resolution is deliberate: it is the cadence that matches the AP rebalance
    clock, it sidesteps the 4-venue hourly candle duplication in the store (daily candles
    are clean single-venue Pyth), and it keeps turnover low (~30–60x/yr) so 5bp taker
    fees do not eat the edge. The 20–30d trailing baseline spans a BTC-dominance cycle
    while still adapting to secular ETH/BTC drift; lagging it by 2 days prevents the
    dislocation from absorbing into its own mean.

Why it persists (capacity + behavioural):
  * Capacity: AP daily rebalance is bounded; one 2-sigma dislocation exceeds a single
    desk's daily size, requiring multi-day convergence. $5M total exposure sits inside
    that band.
  * Behavioural: retail leverage on HL concentrates in the recently-winning leg (FOMO
    into ETH after an upgrade headline; into BTC after an ETF-inflow print); that retail
    layer extends the dislocation past where institutional flow alone would close it.

Execution: both legs land on Hyperliquid (universe.venues = [hyperliquid]); the pair is
ETH-PERP + BTC-PERP, dollar-equal at 45% of equity per leg (gross 90%, inside
max_position_size=0.95). Hold until |z| <= z_exit (convergence) OR hold_max_d timer
expires; whichever first. No overlapping entries — re-evaluate only when flat.
"""
from __future__ import annotations

from typing import List, Optional

import numpy as np
from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_SECS_PER_DAY = 86400


class EthBtcDailyPairRev(Strategy):
    """Daily dollar-neutral mean-reversion of log(ETH/BTC): SHORT rich leg + LONG cheap leg."""

    PRIMARY: str = "ETH-PERP"
    HEDGE: str = "BTC-PERP"

    def __init__(
        self,
        base_window_d: int = 20,
        lag_d: int = 2,
        z_entry: float = 2.0,
        z_exit: float = 0.5,
        hold_max_d: int = 10,
        leg_size_pct: float = 0.45,
    ) -> None:
        self.base_window_d = int(base_window_d)
        self.lag_d = int(lag_d)
        self.z_entry = float(z_entry)
        self.z_exit = float(z_exit)
        self.hold_max_d = int(hold_max_d)
        self.leg_size_pct = float(leg_size_pct)
        self._ratio_hist: List[float] = []
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"EthBtcDailyPairRev("
            f"w={self.base_window_d}d,lag={self.lag_d}d,"
            f"ze={self.z_entry},zx={self.z_exit},h{self.hold_max_d}d)"
        )

    def reset(self) -> None:
        self._ratio_hist = []
        self._entry_ts = None

    def _close_pair(self, ctx: object) -> None:
        ctx.close_position(self.PRIMARY)
        ctx.close_position(self.HEDGE)
        self._entry_ts = None

    def _has_position(self, ctx: object) -> bool:
        for p in ctx.positions:
            if p.market in (self.PRIMARY, self.HEDGE) and abs(p.size) > 1e-12:
                return True
        return False

    def _z_lagged(self, current_ratio: float) -> Optional[float]:
        """Z-score current_ratio against the trailing baseline window, EXCLUDING
        the most-recent lag_d bars. None if history insufficient or zero-variance."""
        needed = self.base_window_d + self.lag_d
        if len(self._ratio_hist) < needed:
            return None
        end_idx = len(self._ratio_hist) - self.lag_d
        start_idx = end_idx - self.base_window_d
        if start_idx < 0:
            return None
        arr = np.asarray(self._ratio_hist[start_idx:end_idx], dtype=float)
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
        cap = self.base_window_d + self.lag_d + 8
        if len(self._ratio_hist) > cap:
            self._ratio_hist = self._ratio_hist[-cap:]

        ts = int(candle.ts)

        # Manage existing pair: convergence exit OR time-stop.
        if self._has_position(ctx) and self._entry_ts is not None:
            elapsed_d = (ts - self._entry_ts) // _SECS_PER_DAY
            z = self._z_lagged(ratio)
            if z is not None and abs(z) <= self.z_exit:
                self._close_pair(ctx)
                return Signal.HOLD
            if elapsed_d >= self.hold_max_d:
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

        # z > 0 -> ETH rich vs BTC -> SHORT ETH + LONG BTC.
        # z < 0 -> ETH cheap vs BTC -> LONG ETH + SHORT BTC.
        if z > 0:
            ctx.market_order(self.PRIMARY, Side.SHORT, eth_size)
            ctx.market_order(self.HEDGE, Side.LONG, btc_size)
        else:
            ctx.market_order(self.PRIMARY, Side.LONG, eth_size)
            ctx.market_order(self.HEDGE, Side.SHORT, btc_size)
        self._entry_ts = ts
        return Signal.HOLD
