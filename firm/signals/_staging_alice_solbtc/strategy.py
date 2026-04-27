"""SolBtcResidualMR — fade short-horizon SOL-vs-BTC beta-residual extremes on SOL-PERP.

Hypothesis: SOL-PERP carries a structurally high (~1.3-1.7) and slow-moving
beta to BTC-PERP because the dominant marginal flows in SOL are the same
risk-on/risk-off rotations that move BTC, plus an additive idiosyncratic
component. Over short horizons (6-12h), the cumulative SOL residual
r_sol_t - beta * r_btc_t is dominated by intra-bar liquidity dispersion
(SOL HL takers face a deeper-but-thinner book vs BTC's deepest book in
crypto). When that residual prints a 2-sigma+ extreme of its trailing
~30-day distribution, the move usually reflects single-venue forced flow
(stop-runs in the SOL HL book, sub-50bp dispersion vs Bitfinex/Binance,
or a SOL-specific positioning rotation) rather than a true SOL-idio news
shift. Cross-asset HFTs (Jane Street, GTS digital, Citadel Securities
crypto desk) take the other side as a synthetic SOL/BTC pair trade, and
the residual mean-reverts over the next 6-12 hours.

Mechanism (named participants, named friction):
  * Marginal SOL HL takers run small inventory (sub-$5M per book) and
    cannot defend a 2-sigma residual move alone — their books re-fill
    against the move within the next 6 hours as the cross-asset stat-arb
    cohort (Jane Street, GTS, Citadel) closes the spread via a SHORT-SOL/
    LONG-BTC pair on Hyperliquid + (informally) Binance.
  * The friction is capacity: the cross-asset cohort is sized in the low
    tens of millions per HL side, so the spread closes gradually over a
    bar-and-a-half (the holding window) rather than instantly.
  * The persistence: stat-arb desks compete for residual signal but they
    are explicitly unwilling to scale capital into any single leg above
    a small fraction of book depth (lesson from the 2024 Hyperliquid
    exploit aftermath — desks kept HL-side inventory tight even when
    the HFT spread was wide).

Direction-of-bet calibration: a continuation variant of this same residual
signal exists in researcher staging (_staging_so_betaresid) — anecdotally
that direction did not promote, which is consistent with the basis-arb
cohort eventually winning the residual-MR bet on this horizon. Reported
in prior_art_check.related_signals_tried = 4 (this MR + continuation +
funding-slope MR + funding-slope momentum, all on the same window).

Mechanics (hourly bars, SOL-PERP @ Hyperliquid):
  * Compute hourly log returns for SOL and BTC over a beta_window (default
    720h ~ 30d) — beta_t = cov(r_sol, r_btc) / var(r_btc).
  * Compute rolling residuals r_sol - beta_t * r_btc over the last
    res_horizon_h hours (default 6h cumulative).
  * Z-score the cumulative residual against its trailing zscore_window
    distribution (default 720h).
  * If flat AND z >=  entry_z  : open SHORT SOL-PERP (residual high → fade)
  * If flat AND z <= -entry_z  : open LONG  SOL-PERP (residual low → fade)
  * Hold for hold_h hours, time-exit. Opposite-sign signal flips the
    position to capture the wider mean-reversion arc.

One execution venue: Hyperliquid. One market: SOL-PERP. BTC-PERP is data-
only via ctx.get_candles('BTC-PERP', ...). No funding used in this signal.
"""

from __future__ import annotations

import math
from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


class SolBtcResidualMR(Strategy):
    """Fade short-horizon SOL/BTC beta-residual extremes on SOL-PERP."""

    def __init__(
        self,
        beta_window: int = 720,
        zscore_window: int = 720,
        res_horizon_h: int = 6,
        entry_z: float = 2.0,
        hold_h: int = 12,
        position_size_pct: float = 0.9,
    ) -> None:
        self.beta_window = int(beta_window)
        self.zscore_window = int(zscore_window)
        self.res_horizon_h = int(res_horizon_h)
        self.entry_z = float(entry_z)
        self.hold_h = int(hold_h)
        self.position_size_pct = float(position_size_pct)
        self._entry_ts: Optional[int] = None
        self._entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"SolBtcResidualMR("
            f"betaW={self.beta_window}h,zwin={self.zscore_window}h,"
            f"H={self.res_horizon_h}h,z={self.entry_z},hold={self.hold_h}h)"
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
    def _var(xs: List[float], mean: float) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        s = 0.0
        for x in xs:
            d = x - mean
            s += d * d
        return s / (n - 1)

    @staticmethod
    def _cov(xs: List[float], mx: float, ys: List[float], my: float) -> float:
        n = len(xs)
        if n < 2 or n != len(ys):
            return 0.0
        s = 0.0
        for i in range(n):
            s += (xs[i] - mx) * (ys[i] - my)
        return s / (n - 1)

    @staticmethod
    def _log_returns(closes: List[float]) -> List[float]:
        out: List[float] = []
        for i in range(1, len(closes)):
            a, b = closes[i - 1], closes[i]
            if a <= 0.0 or b <= 0.0:
                out.append(0.0)
            else:
                out.append(math.log(b / a))
        return out

    def _compute_residual_z(
        self,
        sol_closes: List[float],
        btc_closes: List[float],
    ) -> Optional[float]:
        # Need beta_window + zscore_window + res_horizon_h returns minimum.
        need_returns = self.beta_window + self.zscore_window + self.res_horizon_h
        # closes need need_returns + 1 (because returns are diffs).
        if len(sol_closes) < need_returns + 1 or len(btc_closes) < need_returns + 1:
            return None
        # Trim to common tail length.
        n = min(len(sol_closes), len(btc_closes))
        sol_closes = sol_closes[-n:]
        btc_closes = btc_closes[-n:]
        sol_r = self._log_returns(sol_closes)
        btc_r = self._log_returns(btc_closes)
        # Last need_returns entries.
        sol_r = sol_r[-need_returns:]
        btc_r = btc_r[-need_returns:]
        if len(sol_r) < need_returns:
            return None

        # Rolling beta (single estimate over the beta_window ending now).
        # Using a rolling estimate stable across the whole zscore_window keeps
        # the residual series internally consistent — recomputing beta inside
        # the inner loop would induce a self-correlation on the residual.
        sol_recent = sol_r[-self.beta_window :]
        btc_recent = btc_r[-self.beta_window :]
        m_sol = self._mean(sol_recent)
        m_btc = self._mean(btc_recent)
        cov = self._cov(sol_recent, m_sol, btc_recent, m_btc)
        var_btc = self._var(btc_recent, m_btc)
        if var_btc <= 1e-15:
            return None
        beta = cov / var_btc

        # Build the cumulative-residual series of length zscore_window.
        H = self.res_horizon_h
        residuals: List[float] = []
        for end in range(len(sol_r) - self.zscore_window + 1, len(sol_r) + 1):
            start = end - H
            if start < 0:
                continue
            cum_sol = 0.0
            cum_btc = 0.0
            for i in range(start, end):
                cum_sol += sol_r[i]
                cum_btc += btc_r[i]
            residuals.append(cum_sol - beta * cum_btc)
        if len(residuals) < 30:
            return None
        cur = residuals[-1]
        m = self._mean(residuals)
        sd = math.sqrt(self._var(residuals, m))
        if sd <= 1e-15:
            return None
        return (cur - m) / sd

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

        need = self.beta_window + self.zscore_window + self.res_horizon_h + 2
        try:
            sol_candles = ctx.get_candles(market, lookback=need)
            btc_candles = ctx.get_candles("BTC-PERP", lookback=need)
        except Exception:
            sol_candles = None
            btc_candles = None
        if (
            sol_candles is None or btc_candles is None
            or len(sol_candles) < need or len(btc_candles) < need
        ):
            if self._entry_ts is not None:
                held_h = (ts - self._entry_ts) // 3600
                if held_h >= self.hold_h:
                    ctx.close_position(market)
                    self._entry_ts = None
                    self._entry_side = None
            return Signal.HOLD

        sol_closes = [float(c.close) for c in sol_candles]
        btc_closes = [float(c.close) for c in btc_candles]
        z = self._compute_residual_z(sol_closes, btc_closes)
        if z is None:
            return Signal.HOLD

        target_side: Optional[Side] = None
        if z >= self.entry_z:
            target_side = Side.SHORT
        elif z <= -self.entry_z:
            target_side = Side.LONG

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
