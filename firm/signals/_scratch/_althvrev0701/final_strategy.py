"""Volatility-regime-gated thrust fade on DOGE-PERP.

Hypothesis: DOGE is the highest-beta, most retail-dominated large perp. Its
directional thrusts split into two populations. In calm regimes a 3h thrust is
informed narrative/momentum flow that keeps going (fading it loses -- DOGE
trends hard, which is why the desk's DOGE book is momentum/calendar, never a
naive reversion). In HIGH-volatility regimes the marginal flow producing the
same-sized thrust is instead forced: over-levered retail longs/shorts getting
liquidated in clusters, whose market orders sweep resting stops into thin
weekend/off-hours books and overshoot fair value. That overshoot has no
follow-through demand once the stop cascade completes, so liquidity-providing
desks (market-makers, basis desks) lean against the dislocation and price
reverts over ~24h. We fade a 3h directional thrust ONLY when DOGE's trailing
168h realized vol sits in the high-vol tail (>=70th percentile of its own
trailing 720h vol distribution). Symmetric long/short: fade forced up-thrusts
short, fade forced down-thrusts long.

Mechanism / participants: leveraged retail and trend CTAs are liquidated in
clusters during stressed regimes; forced market orders sweep obvious swing-level
stops, spiking price past where informed flow would take it. Market-makers /
basis desks refill the swept book and unwind accumulated inventory back toward
the pre-spike level over ~24h. The vol-regime gate is the entire edge: it
restricts the trade to the regime where the thrust is mechanically forced rather
than informed. Ungated DOGE thrust-fade is a loser (full-window rf-adj -0.89,
both date-split halves gross-NEGATIVE, dd -51%) precisely because in calm
regimes DOGE thrusts are informed momentum -- fading them fights the trend.

Why it persists (behavioral + capacity): stop-placement at obvious swing levels
and over-leverage in volatile regimes are persistent retail behaviors,
especially concentrated in a meme name like DOGE where retail leverage is
highest. The reversion window is short (~24h) and per-event size is modest, so
the largest basis desks do not fully arb it away -- it is capacity-limited
liquidity provision, not a free lunch. DOGE's meme/retail beta is orthogonal to
the desk's existing L2/majors reversion book, so this is a genuinely independent
cell of the vol-gated alt-reversion family (seihvrev/injrevn/alvgfade), not a
correlated re-bundle.

Single-market, symmetric long/short via ctx.market_order. No funding used: pure
price + realized-vol regime, single-market -- safe in the bridge. Position size
0.22x equity keeps max drawdown (-17.9%) inside the 20% circuit breaker.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class DogeVolRegimeThrustFade(Strategy):
    """Fade a 3h DOGE thrust only in the high-vol regime (>=70th pctile/720h). Hold 24h."""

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
            f"DogeVolRegimeThrustFade(tb{self.thrust_lb}h,z{self.z_thresh},"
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
