"""SolBtcResidualMomentum: ride extremes in beta-hedged SOL-vs-BTC residual returns.

Test variant inverting the SolBtcResidualReversion entry direction. Used
ONLY in the staging exploration to determine which direction has edge
before final commit. Not for submission.
"""
from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolBtcResidualMomentum(Strategy):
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
            f"SolBtcResidualMomentum(bl={self.beta_lookback},"
            f"cw={self.cum_window},zl={self.z_lookback},"
            f"z={self.z_threshold},h={self.hold_hours})"
        )

    def reset(self) -> None:
        self.cum_history = []
        self.entry_bar = -1
        self.entry_side = None
        self.bar_count = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        self.bar_count += 1
        need = max(self.beta_lookback, self.cum_window) + 2
        if len(history) < need or ctx is None:
            return Signal.HOLD
        btc_candles = ctx.get_candles("BTC-PERP", lookback=need + 1)
        if not btc_candles or len(btc_candles) < need:
            return Signal.HOLD
        n = min(len(history), len(btc_candles))
        if n < need:
            return Signal.HOLD
        sol_close = np.asarray([c.close for c in history[-n:]], dtype=float)
        btc_close = np.asarray([c.close for c in btc_candles[-n:]], dtype=float)
        if (sol_close <= 0).any() or (btc_close <= 0).any():
            return Signal.HOLD
        r_sol = np.diff(np.log(sol_close))
        r_btc = np.diff(np.log(btc_close))
        if len(r_btc) < self.beta_lookback:
            return Signal.HOLD
        rs_b = r_sol[-self.beta_lookback:]
        rb_b = r_btc[-self.beta_lookback:]
        var_btc = float(np.var(rb_b, ddof=0))
        if var_btc <= 0.0:
            return Signal.HOLD
        cov = float(np.mean((rs_b - rs_b.mean()) * (rb_b - rb_b.mean())))
        beta = cov / var_btc
        if not math.isfinite(beta):
            return Signal.HOLD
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
        if sd <= 0.0:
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
        if size <= 0:
            return Signal.HOLD

        if z >= self.z_threshold:
            try:
                ctx.market_order("SOL-PERP", Side.LONG, size, tag="resid_mom_long")
            except Exception:
                return Signal.HOLD
            self.entry_side = Side.LONG
            self.entry_bar = self.bar_count
            return Signal.HOLD
        if z <= -self.z_threshold:
            try:
                ctx.market_order("SOL-PERP", Side.SHORT, size, tag="resid_mom_short")
            except Exception:
                return Signal.HOLD
            self.entry_side = Side.SHORT
            self.entry_bar = self.bar_count
            return Signal.HOLD
        return Signal.HOLD
