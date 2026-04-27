"""SOL-vs-BTC residual mean reversion (one-sided fade of SOL outperformance).

Hypothesis: When SOL-PERP's hourly log-return is anomalously HIGH relative
to its rolling-beta-implied move from BTC-PERP (residual z-score >= z_thr
on its 168h trailing distribution), the next 4-6h forward return is
negative as cross-venue stat-arb desks (Wintermute / GSR / Galaxy on
HL/Drift/Binance) put on a short-SOL / long-BTC pair to compress the
basis. The fade leg is one-sided because the asymmetric (down-residual)
case fails OOS in our pre-registered window — only fade SOL's
outperformance, not its underperformance.

Trading rule (single venue execution = Hyperliquid SOL-PERP only;
BTC-PERP is data-only — used for residual calc):
  on each hour bar:
    let r_sol = log(close_sol[t] / close_sol[t-1])
    let r_btc = log(close_btc[t] / close_btc[t-1])
    rolling 168h beta = cov(r_sol, r_btc) / var(r_btc) over the prior 168h window
    residual = r_sol - beta * r_btc
    z = (residual - mean_168h(residual)) / std_168h(residual)
    if no SOL position and z >= z_thr:
        open SHORT SOL, size = position_frac * cash / mark
        record entry bar index
    if SOL position open and (bars_held >= hold_bars OR z <= 0):
        close position
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional

import numpy as np

from flint.models import Candle, Side, Signal
from flint.strategy.base import Strategy


class SolBtcResidualFade(Strategy):
    """Fade SOL's outperformance vs BTC after a +z residual thrust.

    Parameters
    ----------
    z_thr : float
        Residual z-score threshold for entry. We fade only positive z (SOL
        outperformed BTC); negative z is excluded — pre-registered.
    hold_bars : int
        Maximum holding period in hours. Position is force-closed after
        this many bars regardless of z behaviour.
    beta_window : int
        Rolling window (hours) for beta and residual statistics.
    position_frac : float
        Fraction of cash deployed per entry. 0.6 leaves headroom for
        fee/slippage and avoids ever having to be force-flattened by the
        engine's margin guard.
    """

    def __init__(
        self,
        z_thr: float = 1.5,
        hold_bars: int = 4,
        beta_window: int = 168,
        position_frac: float = 0.6,
    ) -> None:
        self.z_thr = z_thr
        self.hold_bars = hold_bars
        self.beta_window = beta_window
        self.position_frac = position_frac
        # state
        self._entry_bar: Optional[int] = None
        self._bar_idx: int = 0

    @property
    def name(self) -> str:
        return f"SolBtcResidualFade(z={self.z_thr},h={self.hold_bars}h,W={self.beta_window})"

    def reset(self) -> None:
        self._entry_bar = None
        self._bar_idx = 0

    @classmethod
    def parameters(cls) -> Dict[str, dict]:
        return {
            "z_thr": {"type": "float", "low": 1.0, "high": 3.0, "default": 1.5},
            "hold_bars": {"type": "int", "low": 2, "high": 12, "default": 4},
            "beta_window": {"type": "int", "low": 72, "high": 336, "default": 168},
        }

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        self._bar_idx += 1

        # The Flint store may contain the same (market, resolution_s, ts)
        # row tagged from multiple venues (pyth / hyperliquid / okx). The
        # bridge loads ALL of them, so the primary `history` and the BTC
        # ctx history both contain duplicate timestamps. We dedupe by ts
        # (last write wins) and require enough UNIQUE common timestamps
        # before computing. Ask for a generous lookback so dedupe leaves
        # enough unique rows.
        if ctx is None:
            return Signal.HOLD

        ask = (self.beta_window + 2) * 4
        btc_hist = ctx.get_candles("BTC-PERP", lookback=ask)
        if not btc_hist:
            return Signal.HOLD

        sol_by_ts: Dict[int, float] = {}
        for c in history[-ask:]:
            sol_by_ts[c.ts] = c.close
        btc_by_ts: Dict[int, float] = {}
        for c in btc_hist[-ask:]:
            btc_by_ts[c.ts] = c.close

        common_ts = sorted(set(sol_by_ts.keys()) & set(btc_by_ts.keys()))
        if len(common_ts) < self.beta_window + 2:
            return Signal.HOLD
        common_ts = common_ts[-(self.beta_window + 2):]

        sol_closes = np.array([sol_by_ts[t] for t in common_ts], dtype=float)
        btc_closes = np.array([btc_by_ts[t] for t in common_ts], dtype=float)
        sol_ret = np.diff(np.log(np.maximum(sol_closes, 1e-9)))
        btc_ret = np.diff(np.log(np.maximum(btc_closes, 1e-9)))

        # Last beta_window+1 returns; use the first beta_window for fitting
        # beta and residual mean/std, and the last return as the current
        # observation.
        if len(sol_ret) < self.beta_window + 1:
            return Signal.HOLD
        sr_window = sol_ret[-(self.beta_window + 1):-1]
        br_window = btc_ret[-(self.beta_window + 1):-1]
        sr_now = sol_ret[-1]
        br_now = btc_ret[-1]

        var_b = float(np.var(br_window))
        if var_b < 1e-14:
            return Signal.HOLD
        cov_sb = float(np.mean((sr_window - sr_window.mean()) * (br_window - br_window.mean())))
        beta = cov_sb / var_b

        # Residual series over the trailing window (point-in-time consistent)
        resid_window = sr_window - beta * br_window
        mu = float(resid_window.mean())
        sd = float(resid_window.std())
        if sd < 1e-9 or not math.isfinite(sd):
            return Signal.HOLD

        resid_now = sr_now - beta * br_now
        z = (resid_now - mu) / sd

        # Find existing SOL position if any
        pos = None
        if hasattr(ctx, "position"):
            try:
                pos = ctx.position(candle.market)
            except Exception:
                pos = None
        if pos is None and hasattr(ctx, "positions"):
            plist = getattr(ctx, "positions", None) or []
            for p in plist:
                # positions may be objects (PositionInfo) or dicts (Rust adapter)
                if isinstance(p, dict):
                    m = p.get("market")
                else:
                    m = getattr(p, "market", None)
                if m == candle.market:
                    pos = p
                    break

        # ---- Exit logic ----
        if pos is not None and self._entry_bar is not None:
            held = self._bar_idx - self._entry_bar
            # Exit if we've held the maximum or if z has reverted to <=0
            if held >= self.hold_bars or z <= 0.0:
                if hasattr(ctx, "close_position"):
                    ctx.close_position(candle.market)
                self._entry_bar = None
            return Signal.HOLD

        # If no engine-reported position but we still think we have one,
        # the engine flattened us via stop / margin / kill-switch — clear
        # state and continue.
        if pos is None and self._entry_bar is not None:
            self._entry_bar = None

        # ---- Entry logic (one-sided fade only) ----
        if pos is None and z >= self.z_thr:
            cash = float(getattr(getattr(ctx, "account", None), "cash", 0.0) or 0.0)
            price = float(candle.close)
            if cash > 0.0 and price > 0.0:
                size = (cash * self.position_frac) / price
                if size > 0.0 and hasattr(ctx, "market_order"):
                    ctx.market_order(candle.market, Side.SHORT, size)
                    self._entry_bar = self._bar_idx
        return Signal.HOLD
