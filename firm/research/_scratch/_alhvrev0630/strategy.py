"""High-vol-regime-gated short-horizon reversion (single alt perp, Hyperliquid).

Forced-flow (liquidation / stop-run) market orders sweep a thin book during
high-vol episodes and push price past fair value. The relative-value / market-
making desk that would fade the overshoot must warehouse perp inventory and pay
wide funding against the crowd; its balance-sheet capacity to do so is lumpy and
constrained, so it steps in slowly and the overshoot reverts over the next ~12h.
In CALM regimes the marginal flow is informed / trend-following, so the same fade
loses money -- which is exactly why UNGATED single-name alt reversion has
repeatedly tested dead. We therefore fade a short-horizon (6h) move ONLY when
trailing realized vol sits in the top ~30% of its own trailing 720h distribution
(the regime where the liquidity-provision premium is actually paid). Symmetric
long/short via ctx.market_order, fixed 12h hold then flatten.

All statistics are TRAILING ONLY (current bar's own trailing distribution, current
vol point excluded from the gate quantile) -- no full-sample normalization, no
look-ahead. Deterministic entries (trailing gate + fixed hold) -> reproduces on
the bridge bit-for-bit.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class HighVolReversion(Strategy):
    """Fade an alt's short-horizon moves only in the high-vol regime; hold then flatten."""

    def __init__(
        self,
        z_lb: int = 6,          # move lookback (h) we fade
        vol_lb: int = 168,      # realized-vol estimation window (h)
        gate_window: int = 720, # trailing window for the vol-percentile gate (h)
        gate_pct: float = 0.70, # only trade when current vol >= this trailing pctile
        z_entry: float = 1.0,   # |z| of the move required to fade
        hold: int = 12,         # bars to hold before flattening
        capital_frac: float = 0.30,
    ):
        self.z_lb = z_lb
        self.vol_lb = vol_lb
        self.gate_window = gate_window
        self.gate_pct = gate_pct
        self.z_entry = z_entry
        self.hold = hold
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"HighVolReversion(zlb{self.z_lb}h,gate{self.gate_pct:.2f},"
            f"H{self.hold}h)"
        )

    def reset(self) -> None:
        self._side = 0          # -1 short, 0 flat, +1 long
        self._hold_left = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = self.gate_window + self.vol_lb + self.z_lb + 2
        if len(history) < need:
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))

        # If holding, count down and flatten at expiry.
        if self._hold_left > 0:
            self._hold_left -= 1
            if self._hold_left == 0:
                ctx.close_position(candle.market)
                self._side = 0
            return Signal.HOLD

        # --- vol-regime gate (trailing only, no look-ahead) ---
        # Rolling realized-vol series (std of rets over vol_lb) at each endpoint in
        # the trailing gate window; compare current vol to its own trailing pctile.
        # Vectorized via cumulative sums so the gate is O(gate_window), not
        # O(gate_window * vol_lb), per bar.
        n = rets.size
        csum = np.concatenate(([0.0], np.cumsum(rets)))
        csum2 = np.concatenate(([0.0], np.cumsum(rets * rets)))
        idx = np.arange(n - self.gate_window, n + 1)  # window end indices
        s = csum[idx] - csum[idx - self.vol_lb]
        s2 = csum2[idx] - csum2[idx - self.vol_lb]
        mean = s / self.vol_lb
        var = np.maximum(s2 / self.vol_lb - mean * mean, 0.0)
        vol_series = np.sqrt(var)
        cur_vol = vol_series[-1]
        hist_vol = vol_series[:-1]
        if cur_vol <= 0 or hist_vol.size == 0:
            return Signal.HOLD
        thresh = np.quantile(hist_vol, self.gate_pct)
        if cur_vol < thresh:
            return Signal.HOLD  # calm regime -> do not fade

        # --- short-horizon move to fade ---
        move = rets[-self.z_lb:].sum()
        z = move / (cur_vol * np.sqrt(self.z_lb))

        target = 0
        if z > self.z_entry:
            target = -1     # up-overshoot -> short
        elif z < -self.z_entry:
            target = 1      # down-overshoot -> long
        if target == 0:
            return Signal.HOLD

        size = (ctx.account.cash * self.capital_frac) / candle.close
        if size <= 0:
            return Signal.HOLD
        side = Side.LONG if target == 1 else Side.SHORT
        ctx.market_order(candle.market, side, size)
        self._side = target
        self._hold_left = self.hold
        return Signal.HOLD
