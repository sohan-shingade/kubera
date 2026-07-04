"""Solana-memecoin relative-value: WIF/BONK log-spread reversion, market-neutral.

WIF (dogwifhat) and BONK are the two dominant Solana-native memecoins. They share
a single tight factor: Solana-ecosystem risk appetite / meme-rotation flow. The
same retail cohort and the same Solana DEX/perp desks treat them as substitutes,
so their RELATIVE price carries a strong mean-reverting component even though each
leg is individually a momentum-trending meme. Idiosyncratic single-name flow -- a
KOL pump, a single CEX listing, an airdrop/seasonal narrative spike on ONE coin --
transiently pushes that leg off the shared Solana-meme factor. The desk that would
close the gap is a meme relative-value desk, but it is severely capacity-limited:
it must warehouse meme single-name basis and pay the punitive perp borrow/funding
that levered MMs refuse, so the spread reverts over hours-to-days, not instantly.

We trade the divergence, not the level: cumulative log-spread
s_t = log(WIF) - beta * log(BONK) with a rolling hedge ratio, z-scored on a
trailing window. When |z| exceeds the entry band, go LONG the cheap leg / SHORT
the rich leg in equal notional; hold until |z| collapses inside the exit band
(hysteresis). Dollar-neutral by construction so market beta nets out AND the
both-positive meme funding tax largely cancels across the two legs -- this is why
a relative-value trade can survive on memes where outright directional meme
strategies die to regime flips and funding bleed.

All statistics are TRAILING ONLY (rolling mean/std/beta over a fixed window) --
no full-sample normalization, no look-ahead. Hysteresis on a trailing z makes
fills deterministic so the backtest reproduces on the bridge.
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
        z_in: float = 2.0,     # entry band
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
        wif = ctx.get_candles(self.PRIMARY, need)
        bonk = ctx.get_candles(self.HEDGE, need)
        if not wif or not bonk:
            return Signal.HOLD
        n = min(len(wif), len(bonk))
        if n < need:
            return Signal.HOLD

        a = np.array([c.close for c in wif[-n:]], dtype=float)
        o = np.array([c.close for c in bonk[-n:]], dtype=float)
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
