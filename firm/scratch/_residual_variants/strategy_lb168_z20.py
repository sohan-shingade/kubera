"""SOL-PERP idiosyncratic residual mean-reversion vs BTC-PERP.

Mechanism:
  SOL has a roughly stable hour-to-hour beta to BTC (typically ~1.0-1.5
  during 2023-2026 sample). When SOL deviates materially from
  beta*r_BTC over a short window, the deviation is almost always driven
  by a SOL-idiosyncratic event: validator outage, on-chain congestion,
  MEME-coin-driven flow concentrated on Solana, or FTX-estate overhang
  news. The overshoot occurs because:

    (1) Cross-asset arb desks (Wintermute, GSR, Flow Traders) trade
        SOL/BTC pair-spread but the SOL leg is liquidity-constrained:
        Hyperliquid SOL-PERP top-of-book depth is ~5-10x thinner than
        BTC, so they cap per-side SOL inventory at ~$5-10M and bleed
        back to neutral over hours, not seconds.
    (2) Retail / discretionary leverage on Solana-linked perps chases
        SOL-specific news momentum into the spike (and capitulates
        on the down-spike) at a rate faster than the cross-asset
        spread book can absorb.
    (3) The Hyperliquid LP vault (HLP) absorbs forced-margin closes
        during the spike as the residual provider of liquidity, and
        its mandate is to bleed back to neutral over the funding
        cycle, providing systematic counter-flow over the next 6-12
        bars.

  Net: when the cumulative idiosyncratic residual over the past 24h
  (sum of (r_sol_t - beta*r_btc_t) hour by hour) exceeds 2 standard
  deviations of its lookback distribution, the next ~12 hours produce
  a partial reversion. We fade by going SHORT on positive residual
  spikes (SOL outperformed BTC sharply) and LONG on negative residual
  drops (SOL underperformed BTC sharply).

Why it (might) persist:
  Capacity-bounded behavioral premium. The cross-asset SOL/BTC arb
  capacity is limited by the smaller leg (SOL); a single arb desk
  cannot fully close the gap inside one bar without moving SOL price
  against itself. Behavioral overshoot from retail leverage and HLP's
  rebalance mandate are hard-coded into the venue mechanics and do not
  arb out at the per-cycle scale. Capacity for an outside fade trade
  is bounded by SOL-PERP top-of-book (~$3-5M per trigger), consistent
  with documented Hyperliquid SOL-PERP depth.

Pre-registered variant set (4 total):
  lookback_h in {72, 168} x z_threshold in {1.5, 2.0}.
  hold_h fixed at 12.
  Submission target = the best honest bridge OOS rf-adjusted Sharpe
  across the 4 variants. Bonferroni-adjusted alpha=0.05/4 = 0.0125
  (per-variant t-stat threshold ~ 2.5).

Pre-registered OOS window:
  2023-11-15 -> 2026-01-15. Single-window bridge backtest. End is
  >=90 days before today (2026-04-24). Frozen before any data look.

Implementation:
  * Universe: "SOL-PERP, BTC-PERP on Hyperliquid". SOL primary
    (trade venue + signal direction); BTC accessed via
    ctx.get_candles("BTC-PERP", lookback=...).
  * One position at a time on SOL. Time-stop at hold_h. Flip on
    opposite signal. No pile-on if same direction.
  * Beta via OLS: beta = cov(r_sol, r_btc) / var(r_btc) on the
    lookback window. No intercept (OLS through origin on log-rets
    is the standard market-model spec at hourly horizon).
  * Bridge applies fee_rate=5bps per leg by default.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Dict, List, Optional

import numpy as np

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy

if TYPE_CHECKING:
    from flint.execution.context import ExecutionContext


class SolBtcResidualReversion(Strategy):
    """Fade SOL idiosyncratic residual (vs BTC) z-score spikes."""

    def __init__(
        self,
        lookback_h: int = 168,
        z_threshold: float = 2.0,
        hold_h: int = 12,
        position_frac: float = 0.5,
    ) -> None:
        self.lookback_h = int(lookback_h)
        self.z_threshold = float(z_threshold)
        self.hold_h = int(hold_h)
        self.position_frac = float(position_frac)
        # Cumulative-residual window: fixed at 24h (one funding cycle on HL).
        self.cum_h = 24
        # State
        self._entry_ts: Optional[int] = None
        self._entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"SolBtcResidualReversion("
            f"lb={self.lookback_h}h,z={self.z_threshold:.1f},"
            f"cum={self.cum_h}h,hold={self.hold_h}h)"
        )

    def reset(self) -> None:
        self._entry_ts = None
        self._entry_side = None

    @classmethod
    def parameters(cls) -> Dict[str, dict]:
        return {
            "lookback_h": {"type": "int", "low": 48, "high": 240, "default": 168},
            "z_threshold": {"type": "float", "low": 1.0, "high": 3.0, "default": 2.0},
            "hold_h": {"type": "int", "low": 6, "high": 48, "default": 12},
        }

    @staticmethod
    def _dedup_closes(history: List[Candle], market: str) -> List[tuple]:
        seen: Dict[int, float] = {}
        for c in history:
            if c.market != market:
                continue
            if c.close > 0:
                seen[int(c.ts)] = float(c.close)
        return sorted(seen.items())

    def _find_position(self, ctx, market: str):
        for p in ctx.positions:
            if p.market == market:
                return p
        return None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional["ExecutionContext"] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # Trade only SOL-PERP. If primary market is something else (shouldn't
        # happen in our universe spec but defensive), don't act.
        if candle.market != "SOL-PERP":
            return Signal.HOLD

        ts = int(candle.ts)
        market = "SOL-PERP"
        pos = self._find_position(ctx, market)

        # 1. Time-stop FIRST.
        if pos is not None and self._entry_ts is not None:
            if ts - self._entry_ts >= self.hold_h * 3600:
                ctx.close_position(market)
                self._entry_ts = None
                self._entry_side = None
                return Signal.HOLD

        # 2. Need enough history for the lookback regression + cumulative window.
        need = self.lookback_h + self.cum_h + 4
        sol_pairs = self._dedup_closes(history, "SOL-PERP")
        btc_hist = ctx.get_candles("BTC-PERP", lookback=need + 50)
        btc_pairs = self._dedup_closes(list(btc_hist), "BTC-PERP")
        if len(sol_pairs) < need or len(btc_pairs) < need:
            return Signal.HOLD

        # 3. Align both streams on the intersection of timestamps.
        sol_map = dict(sol_pairs)
        btc_map = dict(btc_pairs)
        common_ts = sorted(set(sol_map.keys()) & set(btc_map.keys()))
        if len(common_ts) < need:
            return Signal.HOLD
        common_ts = common_ts[-need:]
        sol_closes = np.array([sol_map[t] for t in common_ts], dtype=np.float64)
        btc_closes = np.array([btc_map[t] for t in common_ts], dtype=np.float64)

        # 4. Hourly log returns.
        if (sol_closes <= 0).any() or (btc_closes <= 0).any():
            return Signal.HOLD
        r_sol = np.diff(np.log(sol_closes))
        r_btc = np.diff(np.log(btc_closes))
        # r_sol[-1] corresponds to the last common timestamp's bar return.

        # 5. OLS beta on the lookback window (excluding the most recent
        #    cum_h hours so the cumulative residual is computed on a
        #    forward-looking sample relative to the regression).
        # Lookback for beta = the lookback_h returns ENDING cum_h bars
        # before the latest. This avoids including the very period we
        # are asking "is this an outlier?" about.
        if len(r_sol) < self.lookback_h + self.cum_h:
            return Signal.HOLD
        end_lookback = len(r_sol) - self.cum_h
        start_lookback = end_lookback - self.lookback_h
        if start_lookback < 0:
            return Signal.HOLD
        rs_lb = r_sol[start_lookback:end_lookback]
        rb_lb = r_btc[start_lookback:end_lookback]

        var_b = float(np.var(rb_lb))
        if var_b < 1e-12:
            return Signal.HOLD
        cov_sb = float(np.mean(rs_lb * rb_lb) - np.mean(rs_lb) * np.mean(rb_lb))
        beta = cov_sb / var_b
        # Cap beta to sane range to avoid pathological values from low-vol
        # regimes where var_b is near machine zero.
        if not math.isfinite(beta):
            return Signal.HOLD
        beta = max(min(beta, 4.0), -4.0)

        # 6. Residual series on the lookback window — used to compute
        #    the per-bar residual std (the z-denominator).
        eps_lb = rs_lb - beta * rb_lb
        sd_eps = float(np.std(eps_lb))
        if sd_eps < 1e-9:
            return Signal.HOLD

        # 7. Cumulative residual over the most recent cum_h bars.
        rs_cum = r_sol[-self.cum_h :]
        rb_cum = r_btc[-self.cum_h :]
        eps_cum = rs_cum - beta * rb_cum
        cum_resid = float(np.sum(eps_cum))
        # Z-score: cumulative-resid std under iid is sd_eps * sqrt(cum_h).
        z = cum_resid / (sd_eps * math.sqrt(self.cum_h))

        if not math.isfinite(z):
            return Signal.HOLD

        # 8. Decide signal.
        thr = self.z_threshold
        want_side: Optional[Side] = None
        if z >= thr:
            want_side = Side.SHORT
        elif z <= -thr:
            want_side = Side.LONG

        if want_side is None:
            return Signal.HOLD

        # 9. Position management: don't pile on; flip on opposite.
        if pos is not None:
            if pos.side == want_side:
                return Signal.HOLD
            ctx.close_position(market)
            self._entry_ts = None
            self._entry_side = None

        # 10. Fresh entry.
        price = candle.close
        if price <= 0 or ctx.account.equity <= 0:
            return Signal.HOLD
        notional = ctx.account.equity * self.position_frac
        size = notional / price
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(market, want_side, size, tag="sol_btc_resid_entry")
        self._entry_ts = ts
        self._entry_side = want_side
        return Signal.HOLD
