"""Volatility-regime-gated thrust fade on LINK-PERP.

Hypothesis: LINK is a liquid, widely-arbed alt whose breakouts get *absorbed*
rather than extended (the desk's own LINK breakout-CONTINUATION strategies have
repeatedly died -- "LINK breaks absorbed"). The flip side of an absorbed
breakout is a mean reversion. But a naive fade of every LINK thrust loses,
because in calm regimes the thrusts are small, informative drifts that keep
going. The edge is conditional on REGIME: we fade a 3h directional thrust ONLY
when LINK's trailing realized volatility is in the high-volatility regime
(>=70th percentile of its own trailing 720h vol distribution). In a high-vol
regime the marginal flow producing the thrust is forced/over-levered
liquidation and stop-runs into thin books -- price overshoots fair value and
reverts over the following day as liquidity-providing desks (MM/basis) lean
against the dislocation and refill the swept book.

Mechanism / participants: in stressed (high-vol) regimes, leveraged retail and
trend CTAs get liquidated in clusters; their forced market orders sweep resting
stops above swing highs / below lows, spiking price beyond where informed flow
would take it. There is no follow-through demand once the stop cascade
completes, so the inventory accumulated by liquidity providers is unwound back
toward the pre-spike level over ~24h. The vol-regime gate is what separates this
from a naive price fade: in calm regimes the same z-thrust is informative and
fading it loses; the gate restricts the trade to the regime where the thrust is
mechanically forced rather than informed. Removing the gate collapses the
both-halves date-split Sharpe from ~2.8 to a noise-island ~1.0/-1.1.

Why it persists (behavioral + capacity): stop-placement at obvious swing levels
and over-leverage in volatile regimes are persistent retail behaviors; the
reversion window is short (~24h) and per-event size is modest, so the largest
basis desks do not fully arb it away -- it is capacity-limited liquidity
provision, not a free lunch.

Single-market, symmetric long/short via ctx.market_order so we capture both the
fade-the-forced-pump and fade-the-forced-flush legs. No funding used: pure price
+ realized-vol regime, single-market -- safe in the bridge.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class LinkVolRegimeThrustFade(Strategy):
    """Fade a 3h LINK thrust only in the high-vol regime (>=70th pctile/720h). Hold 24h."""

    def __init__(
        self,
        thrust_lb: int = 3,
        vol_lb: int = 168,
        z_thresh: float = 1.5,
        regime_win: int = 720,
        regime_pctile: float = 70.0,
        hold: int = 24,
        capital_frac: float = 0.22,
    ):
        self.thrust_lb = thrust_lb
        self.vol_lb = vol_lb
        self.z_thresh = z_thresh
        self.regime_win = regime_win
        self.regime_pctile = regime_pctile
        self.hold = hold
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"LinkVolRegimeThrustFade(tb{self.thrust_lb}h,z{self.z_thresh},"
            f"p{int(self.regime_pctile)},H{self.hold}h)"
        )

    def reset(self) -> None:
        self._side = 0
        self._hold_left = 0

    def _rolling_std(self, rets: np.ndarray, w: int) -> np.ndarray:
        """Trailing population std over window w, ending at each index (len = len(rets)-w+1)."""
        n = len(rets)
        if n < w:
            return np.array([])
        c1 = np.cumsum(np.insert(rets, 0, 0.0))
        c2 = np.cumsum(np.insert(rets * rets, 0, 0.0))
        s = c1[w:] - c1[:-w]
        ss = c2[w:] - c2[:-w]
        mean = s / w
        var = np.maximum(ss / w - mean * mean, 0.0)
        return np.sqrt(var)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        # Count down any open position first.
        if self._hold_left > 0:
            self._hold_left -= 1
            if self._hold_left == 0:
                ctx.close_position(candle.market)
                self._side = 0
            return Signal.HOLD

        need = self.regime_win + self.vol_lb + self.thrust_lb + 2
        if len(history) < need:
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))

        # Current realized vol (trailing vol_lb).
        cur_vol = rets[-self.vol_lb:].std()
        if cur_vol <= 0:
            return Signal.HOLD

        # Regime gate: rolling vol_lb-vol over the last regime_win bars; require
        # the current vol to sit in the high-vol tail of its own recent history.
        seg = rets[-(self.regime_win + self.vol_lb):]
        vol_series = self._rolling_std(seg, self.vol_lb)
        if len(vol_series) < 10:
            return Signal.HOLD
        thresh_vol = np.percentile(vol_series, self.regime_pctile)
        if cur_vol < thresh_vol:
            return Signal.HOLD  # calm regime -> do not fade

        # Thrust z-score over thrust_lb bars, scaled by per-bar vol.
        thrust = rets[-self.thrust_lb:].sum()
        z = thrust / (cur_vol * np.sqrt(self.thrust_lb))

        target = 0
        if z > self.z_thresh:
            target = -1   # forced up-thrust -> fade short
        elif z < -self.z_thresh:
            target = 1    # forced down-thrust -> fade long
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
