"""Meme-sector relative-value: DOGE/WIF log-spread reversion, market-neutral.

DOGE (the original memecoin, retail/celebrity-narrative beta) and WIF (the
dominant Solana memecoin) are the two most-traded perp memecoins. They share a
single dominant factor: aggregate retail risk-appetite / "meme-season" flow.
When sentiment turns on, both pump; when it bleeds, both dump. Their RELATIVE
price, however, carries a strong sector-mean-reverting component: an
idiosyncratic single-name catalyst -- a Musk tweet, a CEX listing, a launchpad
narrative rotation, an influencer pump -- transiently pushes ONE leg off the
shared meme factor. The participant who would close that gap is a meme-sector
relative-value desk, but it is capacity-constrained: warehousing a single-name
meme basis means eating that coin's brutal idiosyncratic tail and funding, which
levered MMs avoid, so the spread reverts over hours-to-days, not instantly.

We trade the divergence, not the level: build the cumulative log-spread
s_t = log(DOGE) - beta * log(WIF) with a rolling hedge ratio, z-score it on a
trailing window, and when |z| exceeds an entry band go LONG the cheap leg /
SHORT the rich leg in equal notional, holding until |z| collapses inside an exit
band (hysteresis). Dollar-neutral by construction so market beta and the
perpetual funding tax net across the two legs -- this is why a relative-value
trade survives where outright directional meme strategies die to regime flips
and the funding tax (memes trend, they don't revert single-name -- but the
SPREAD reverts).

All statistics are TRAILING ONLY (rolling mean/std over a fixed window, hedge
ratio over the same window) -- no full-sample normalization, no look-ahead.
Hysteresis on a trailing z makes fills deterministic -> reproduces on the bridge.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class DogeWifSpreadReversion(Strategy):
    """DOGE/WIF log-spread z-reversion, dollar-neutral, hysteresis bands."""

    PRIMARY = "DOGE-PERP"
    HEDGE = "WIF-PERP"

    def __init__(
        self,
        window: int = 168,         # trailing window (hours) for beta + z
        z_in: float = 2.0,         # entry band
        z_out: float = 0.5,        # exit band (hysteresis)
        gross_frac: float = 0.18,  # total two-leg notional / equity
    ):
        self.window = window
        self.z_in = z_in
        self.z_out = z_out
        self.gross_frac = gross_frac
        self._pos = 0  # +1: long DOGE/short WIF ; -1: short DOGE/long WIF ; 0 flat

    @property
    def name(self) -> str:
        return (
            f"DogeWifSpreadReversion(w{self.window}h,zin{self.z_in:.1f},"
            f"zout{self.z_out:.1f},gf{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._pos = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        need = self.window + 2
        doge = ctx.get_candles(self.PRIMARY, need)
        wif = ctx.get_candles(self.HEDGE, need)
        if not doge or not wif:
            return Signal.HOLD
        n = min(len(doge), len(wif))
        if n < need:
            return Signal.HOLD

        d = np.array([c.close for c in doge[-n:]], dtype=float)
        w_ = np.array([c.close for c in wif[-n:]], dtype=float)
        if np.any(d <= 0) or np.any(w_ <= 0):
            return Signal.HOLD

        ld = np.log(d)
        lw = np.log(w_)
        w = self.window
        ld_w = ld[-w:]
        lw_w = lw[-w:]

        # rolling hedge ratio beta = cov(ld,lw)/var(lw) over the window
        var_w = float(np.var(lw_w))
        if var_w <= 0:
            return Signal.HOLD
        beta = float(np.cov(ld_w, lw_w)[0, 1] / var_w)

        spread = ld_w - beta * lw_w
        mu = float(np.mean(spread))
        sd = float(np.std(spread))
        if sd <= 0:
            return Signal.HOLD
        z = (spread[-1] - mu) / sd

        # desired state with hysteresis
        desired = self._pos
        if self._pos == 0:
            if z >= self.z_in:
                desired = -1   # DOGE rich -> short DOGE / long WIF
            elif z <= -self.z_in:
                desired = 1    # DOGE cheap -> long DOGE / short WIF
        else:
            if abs(z) <= self.z_out:
                desired = 0    # converged -> flatten

        if desired == self._pos:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD
        leg_notional = self.gross_frac * eq / 2.0
        pd = float(d[-1])
        pw = float(w_[-1])

        # flatten existing legs first
        if self._pos != 0:
            ctx.close_position(self.PRIMARY)
            ctx.close_position(self.HEDGE)
            self._pos = 0

        if desired != 0:
            size_d = leg_notional / pd
            size_w = leg_notional / pw
            if size_d <= 0 or size_w <= 0:
                return Signal.HOLD
            if desired > 0:
                ctx.market_order(self.PRIMARY, Side.LONG, size_d)
                ctx.market_order(self.HEDGE, Side.SHORT, size_w)
            else:
                ctx.market_order(self.PRIMARY, Side.SHORT, size_d)
                ctx.market_order(self.HEDGE, Side.LONG, size_w)
            self._pos = desired

        return Signal.HOLD
