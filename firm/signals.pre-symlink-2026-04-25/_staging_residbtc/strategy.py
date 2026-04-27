"""SolBtcResidualReversion: fade extremes in beta-hedged SOL-vs-BTC residual returns.

Hypothesis: when SOL hourly returns, after stripping a rolling-beta-hedged
BTC component, cumulate to a high-magnitude residual over an N-hour window,
the residual mean-reverts because cross-asset stat-arb desks (Wintermute,
GSR, Galaxy, B2C2) close the SOL leg of pair-trades back toward neutral as
their per-name VaR caps refill on the next funding cycle.

Mechanism (named participants and frictions):
- Participants: cross-asset crypto stat-arb desks running SOL/BTC pair
  trades (long SOL / short beta-adjusted BTC, or vice versa). These desks
  rebalance hedge ratios on a multi-hour cadence aligned to funding cycles,
  not at the tick level — they are NOT HFT shops.
- Friction: per-name VaR caps. When an idiosyncratic SOL move (validator
  outage, ecosystem rotation, single-name liquidation cascade) blows past
  the BTC hedge, the residual exposure exceeds the per-name VaR allowance.
  The desk closes the SOL leg to bring exposure back below the cap, which
  pushes the residual back toward zero.
- Behavioral amplification: retail momentum chasers compound the
  idiosyncratic move while the institutional unwind is queued, so the
  residual overshoots before reverting. This is why the trade has edge on
  a 12-48h horizon and not on a 5-minute horizon.
- Why persists: capacity-bound. The universe of desks running cross-asset
  stat-arb on the SOL/BTC pair is small (estimate <15 globally). Aggregate
  capacity is on the order of $100-500M, small relative to SOL spot market
  cap — so the spread reverts but does not get arbed away on the multi-hour
  timescale we trade.

Pre-registered variants (6 total, this file ships the DEFAULT):
  v1 (DEFAULT): beta_lb=168, cum=24, z_lb=336, z=1.5, hold=24
  v2:           beta_lb=168, cum=24, z_lb=336, z=2.0, hold=24
  v3:           beta_lb=72,  cum=24, z_lb=336, z=1.5, hold=24
  v4:           beta_lb=168, cum=12, z_lb=336, z=1.5, hold=12
  v5:           beta_lb=168, cum=48, z_lb=336, z=1.5, hold=48
  v6:           beta_lb=168, cum=24, z_lb=720, z=1.5, hold=24
related_signals_tried = 6.

Single execution venue (Hyperliquid). BTC-PERP is queried via ctx.get_candles
for the hedge-ratio computation and residual calculation only — no orders
are sent to BTC. The trade is single-leg directional SOL-PERP.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolBtcResidualReversion(Strategy):
    """Fade beta-hedged SOL/BTC residual extremes on a 24h horizon."""

    def __init__(
        self,
        beta_lookback: int = 168,
        cum_window: int = 24,
        z_lookback: int = 336,
        z_threshold: float = 1.5,
        hold_hours: int = 24,
        position_frac: float = 0.5,
    ) -> None:
        self.beta_lookback = int(beta_lookback)
        self.cum_window = int(cum_window)
        self.z_lookback = int(z_lookback)
        self.z_threshold = float(z_threshold)
        self.hold_hours = int(hold_hours)
        self.position_frac = float(position_frac)
        self.cum_history: List[float] = []
        self.entry_bar: int = -1
        self.entry_side: Optional[Side] = None
        self.bar_count: int = 0

    @property
    def name(self) -> str:
        return (
            f"SolBtcResidualReversion(bl={self.beta_lookback},"
            f"cw={self.cum_window},zl={self.z_lookback},"
            f"z={self.z_threshold},h={self.hold_hours})"
        )

    def reset(self) -> None:
        self.cum_history = []
        self.entry_bar = -1
        self.entry_side = None
        self.bar_count = 0

    @staticmethod
    def _log_returns(closes: np.ndarray) -> np.ndarray:
        return np.diff(np.log(closes))

    def _rolling_beta(self, r_sol: np.ndarray, r_btc: np.ndarray) -> float:
        var_btc = float(np.var(r_btc, ddof=0))
        if var_btc <= 0.0 or not math.isfinite(var_btc):
            return 0.0
        cov = float(np.mean((r_sol - r_sol.mean()) * (r_btc - r_btc.mean())))
        beta = cov / var_btc
        if not math.isfinite(beta):
            return 0.0
        return beta

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        self.bar_count += 1

        need = max(self.beta_lookback, self.cum_window) + 2
        if len(history) < need or ctx is None:
            return Signal.HOLD

        btc_candles = ctx.get_candles("BTC-PERP", lookback=need + 1)
        if not btc_candles or len(btc_candles) < need:
            return Signal.HOLD

        sol_recent = history[-(need):]
        btc_recent = btc_candles[-(need):]
        n = min(len(sol_recent), len(btc_recent))
        if n < need:
            return Signal.HOLD

        sol_close = np.asarray([c.close for c in sol_recent[-n:]], dtype=float)
        btc_close = np.asarray([c.close for c in btc_recent[-n:]], dtype=float)
        if (sol_close <= 0).any() or (btc_close <= 0).any():
            return Signal.HOLD

        r_sol = self._log_returns(sol_close)
        r_btc = self._log_returns(btc_close)
        if len(r_sol) < self.beta_lookback or len(r_btc) < self.beta_lookback:
            return Signal.HOLD

        beta = self._rolling_beta(
            r_sol[-self.beta_lookback:], r_btc[-self.beta_lookback:]
        )
        residuals = r_sol[-self.cum_window:] - beta * r_btc[-self.cum_window:]
        cum_resid = float(np.sum(residuals))
        if not math.isfinite(cum_resid):
            return Signal.HOLD

        self.cum_history.append(cum_resid)
        if len(self.cum_history) > self.z_lookback + 8:
            self.cum_history = self.cum_history[-(self.z_lookback + 8):]

        if self.entry_side is not None:
            held = self.bar_count - self.entry_bar
            if held >= self.hold_hours:
                self.entry_side = None
                self.entry_bar = -1
                try:
                    ctx.close_position("SOL-PERP")
                except Exception:
                    pass
            return Signal.HOLD

        if len(self.cum_history) < self.z_lookback:
            return Signal.HOLD
        window = np.asarray(self.cum_history[-self.z_lookback:], dtype=float)
        mu = float(np.mean(window))
        sd = float(np.std(window, ddof=0))
        if sd <= 0.0 or not math.isfinite(sd):
            return Signal.HOLD
        z = (cum_resid - mu) / sd
        if not math.isfinite(z):
            return Signal.HOLD

        equity = 0.0
        try:
            equity = float(ctx.account.equity)
        except Exception:
            return Signal.HOLD
        price = float(candle.close)
        if price <= 0 or equity <= 0:
            return Signal.HOLD
        size = (equity * self.position_frac) / price
        if size <= 0 or not math.isfinite(size):
            return Signal.HOLD

        if z >= self.z_threshold:
            try:
                ctx.market_order("SOL-PERP", Side.SHORT, size, tag="resid_short")
            except Exception:
                return Signal.HOLD
            self.entry_side = Side.SHORT
            self.entry_bar = self.bar_count
            return Signal.HOLD

        if z <= -self.z_threshold:
            try:
                ctx.market_order("SOL-PERP", Side.LONG, size, tag="resid_long")
            except Exception:
                return Signal.HOLD
            self.entry_side = Side.LONG
            self.entry_bar = self.bar_count
            return Signal.HOLD

        return Signal.HOLD
