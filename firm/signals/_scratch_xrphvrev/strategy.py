"""High-vol-gated short-horizon overreaction reversion on XRP-PERP.

Hypothesis: XRP is a retail-dominated, headline-driven perp (ETF/legal/listing
flow). When realized volatility is already ELEVATED, market-makers widen spreads
and pull depth; retail momentum-chases sharp 3-6h price thrusts into thin books,
overshooting fair value. As passive liquidity refills and the crowded
short-horizon position unwinds, price mean-reverts over the following 12-24h. In
CALM regimes depth is ample, thrusts carry information, and fading them loses --
so the volatility gate is the edge, not the raw fade.

We fade the thrust ONLY in the high-vol regime: z = ret_thrust / (vol*sqrt(lb));
enter opposite the thrust when |z| > z_thresh AND current rolling vol sits in the
top (100 - p_gate)% of its own trailing 720h distribution. Hold a fixed window,
then flatten. Single-market, symmetric long/short via ctx.market_order so we
capture both the short-the-pump and long-the-dip legs.

PRICE ONLY -- no funding, deliberately (queue is funding-saturated). All stats are
TRAILING ONLY (rolling std + trailing percentile), no full-sample normalization,
no look-ahead. Fixed hold + threshold entry -> deterministic fills -> reproduces
on the bridge.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class XrpHighVolReversion(Strategy):
    """Fade XRP 3-6h thrusts, gated to high-vol regime (vol >= p70 of 720h)."""

    def __init__(
        self,
        thrust_lb: int = 3,
        vol_lb: int = 168,
        z_thresh: float = 1.5,
        hold: int = 24,
        gate_win: int = 720,
        p_gate: float = 70.0,
        capital_frac: float = 0.28,
    ):
        self.thrust_lb = thrust_lb
        self.vol_lb = vol_lb
        self.z_thresh = z_thresh
        self.hold = hold
        self.gate_win = gate_win
        self.p_gate = p_gate
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"XrpHighVolReversion(lb{self.thrust_lb}h,z{self.z_thresh},"
            f"H{self.hold}h,p{int(self.p_gate)})"
        )

    def reset(self) -> None:
        self._side = 0          # -1 short, 0 flat, +1 long
        self._hold_left = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # need enough history to build the trailing vol distribution
        need = self.gate_win + self.vol_lb + self.thrust_lb + 2
        if len(history) < need:
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))

        # rolling realized vol series over the last gate_win bars (trailing only).
        # vol_t = population std of the vol_lb returns ending at t. Computed with
        # prefix sums so it is O(N) not O(win*vol_lb) -- identical numerics to
        # np.std(seg) (ddof=0).
        L = self.vol_lb
        c1 = np.concatenate(([0.0], np.cumsum(rets)))
        c2 = np.concatenate(([0.0], np.cumsum(rets * rets)))
        # window ending at ret-index j (inclusive) uses rets[j-L+1 : j+1]
        j = np.arange(L - 1, len(rets))            # valid end indices
        s = c1[j + 1] - c1[j + 1 - L]
        s2 = c2[j + 1] - c2[j + 1 - L]
        var = s2 / L - (s / L) ** 2
        roll_vol = np.sqrt(np.maximum(var, 0.0))   # one vol per valid end
        win = self.gate_win
        vol_series = roll_vol[-win:]
        cur_vol = vol_series[-1]
        if cur_vol <= 0:
            return Signal.HOLD
        gate_level = np.percentile(vol_series, self.p_gate)

        thrust = rets[-self.thrust_lb:].sum()
        z = thrust / (cur_vol * np.sqrt(self.thrust_lb))

        # count down an existing held position
        if self._hold_left > 0:
            self._hold_left -= 1
            if self._hold_left == 0:
                ctx.close_position(candle.market)
                self._side = 0
            return Signal.HOLD

        # gate: only act in the high-vol regime
        if cur_vol < gate_level:
            return Signal.HOLD

        target = 0
        if z > self.z_thresh:
            target = -1            # up-thrust -> short
        elif z < -self.z_thresh:
            target = 1             # down-thrust -> long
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
