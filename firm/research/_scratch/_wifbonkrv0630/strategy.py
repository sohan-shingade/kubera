"""Memecoin-sector relative-value: WIF/BONK log-spread reversion, market-neutral.

WIF (dogwifhat) and BONK are the two dominant Solana-ecosystem memecoins. They
share one overwhelming common factor: Solana retail/degen risk appetite. The same
rotation flow -- KOL attention, Solana TVL/price beta, exchange-listing waves,
airdrop-farming cycles -- treats them as near-substitutes, so their RELATIVE price
carries a strong sector-mean-reverting component. Idiosyncratic single-name flow
(one memecoin gets a fresh listing, a celebrity tweet, a launchpad event, an
unlock) transiently pushes ONE leg off the shared memecoin factor. The participant
who would arb that gap is a memecoin relative-value / market-making desk, but it is
acutely capacity-constrained here: memecoin perp borrow is scarce and expensive,
realized vol is enormous, and levered MMs refuse to warehouse the single-name basis
overnight. So the divergence reverts over hours-to-days, not instantly.

We trade the divergence, not the level: build the log-spread
s_t = log(WIF) - beta * log(BONK) with a rolling hedge ratio, z-score it on a
trailing window, and when |z| exceeds an entry band go LONG the cheap leg /
SHORT the rich leg in equal notional, holding until |z| collapses inside an exit
band (hysteresis). Dollar-neutral by construction so market beta and the perpetual
funding tax net across the two legs -- this is why a relative-value trade survives
in the memecoin sector where outright directional memecoin strategies die to
violent regime flips. Hysteresis on a trailing z makes fills deterministic ->
reproduces on the bridge.

All statistics are TRAILING ONLY (rolling mean/std over a fixed window, hedge
ratio over the same window) -- no full-sample normalization, no look-ahead.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class WifBonkSpreadReversion(Strategy):
    """WIF/BONK log-spread z-reversion, dollar-neutral, hysteresis bands."""

    PRIMARY = "WIF-PERP"
    HEDGE = "BONK-PERP"

    def __init__(
        self,
        window: int = 168,     # trailing window (hours) for beta + z
        z_in: float = 1.5,     # entry band
        z_out: float = 0.5,    # exit band (hysteresis)
        gross_frac: float = 0.18,  # total two-leg notional / equity
    ):
        self.window = window
        self.z_in = z_in
        self.z_out = z_out
        self.gross_frac = gross_frac
        self._pos = 0  # +1: long WIF/short BONK ; -1: short WIF/long BONK ; 0 flat

    @property
    def name(self) -> str:
        return (
            f"WifBonkSpreadReversion(w{self.window}h,zin{self.z_in:.1f},"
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
        arb = ctx.get_candles(self.PRIMARY, need)
        op = ctx.get_candles(self.HEDGE, need)
        if not arb or not op:
            return Signal.HOLD
        n = min(len(arb), len(op))
        if n < need:
            return Signal.HOLD

        a = np.array([c.close for c in arb[-n:]], dtype=float)
        o = np.array([c.close for c in op[-n:]], dtype=float)
        if np.any(a <= 0) or np.any(o <= 0):
            return Signal.HOLD

        la = np.log(a)
        lo = np.log(o)
        w = self.window
        la_w = la[-w:]
        lo_w = lo[-w:]

        # rolling hedge ratio beta = cov(la,lo)/var(lo) over the window
        var_o = float(np.var(lo_w))
        if var_o <= 0:
            return Signal.HOLD
        beta = float(np.cov(la_w, lo_w)[0, 1] / var_o)

        spread = la_w - beta * lo_w
        mu = float(np.mean(spread))
        sd = float(np.std(spread))
        if sd <= 0:
            return Signal.HOLD
        z = (spread[-1] - mu) / sd

        # desired state with hysteresis
        desired = self._pos
        if self._pos == 0:
            if z >= self.z_in:
                desired = -1   # WIF rich -> short WIF / long BONK
            elif z <= -self.z_in:
                desired = 1    # WIF cheap -> long WIF / short BONK
        else:
            if abs(z) <= self.z_out:
                desired = 0    # converged -> flatten

        if desired == self._pos:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD
        leg_notional = self.gross_frac * eq / 2.0
        pa = float(a[-1])
        po = float(o[-1])

        # flatten existing legs first
        if self._pos != 0:
            ctx.close_position(self.PRIMARY)
            ctx.close_position(self.HEDGE)
            self._pos = 0

        if desired != 0:
            size_a = leg_notional / pa
            size_o = leg_notional / po
            if size_a <= 0 or size_o <= 0:
                return Signal.HOLD
            if desired > 0:
                ctx.market_order(self.PRIMARY, Side.LONG, size_a)
                ctx.market_order(self.HEDGE, Side.SHORT, size_o)
            else:
                ctx.market_order(self.PRIMARY, Side.SHORT, size_a)
                ctx.market_order(self.HEDGE, Side.LONG, size_o)
            self._pos = desired

        return Signal.HOLD
