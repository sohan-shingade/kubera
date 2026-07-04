"""Cosmos-sector relative-value: INJ/TIA log-spread reversion, market-neutral.

INJ (Injective) and TIA (Celestia) are two mid-cap Cosmos-ecosystem perps that
share a Cosmos/ATOM narrative-beta: IBC connectivity, staking-yield rotation, and
the same ecosystem desks treat them as the liquid expression of "Cosmos risk."
Their relative price therefore carries a sector-mean-reverting component.
Idiosyncratic single-name flow -- a TIA token-unlock cliff, an INJ burn-auction,
a single-exchange listing, a chain-specific governance event -- transiently pushes
ONE leg off the shared factor. The participant who would close that gap is a
sector relative-value desk, but it is capacity-constrained (it must warehouse the
single-name unlock/borrow risk that levered MMs avoid), so the spread reverts over
hours-to-days rather than instantly.

We trade the divergence, not the level: build s_t = log(INJ) - beta * log(TIA)
with a rolling hedge ratio, z-score it on a trailing window, and when |z| exceeds
an entry band go LONG the cheap leg / SHORT the rich leg in equal notional,
holding until |z| collapses inside an exit band (hysteresis). Dollar-neutral by
construction so market beta and the perpetual funding tax net across the two legs
-- this is why a relative-value trade survives on alts where outright directional
alt strategies die to regime flips and funding.

All statistics are TRAILING ONLY (rolling mean/std + hedge ratio over a fixed
window) -- no full-sample normalization, no look-ahead. Hysteresis on a trailing z
makes fills deterministic -> reproduces on the bridge.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class InjTiaSpreadReversion(Strategy):
    """INJ/TIA log-spread z-reversion, dollar-neutral, hysteresis bands."""

    PRIMARY = "INJ-PERP"
    HEDGE = "TIA-PERP"

    def __init__(
        self,
        window: int = 336,     # trailing window (hours) for beta + z
        z_in: float = 1.5,     # entry band
        z_out: float = 0.5,    # exit band (hysteresis)
        gross_frac: float = 0.18,  # total two-leg notional / equity
    ):
        self.window = window
        self.z_in = z_in
        self.z_out = z_out
        self.gross_frac = gross_frac
        self._pos = 0  # +1: long INJ/short TIA ; -1: short INJ/long TIA ; 0 flat

    @property
    def name(self) -> str:
        return (
            f"InjTiaSpreadReversion(w{self.window}h,zin{self.z_in:.1f},"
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
        inj = ctx.get_candles(self.PRIMARY, need)
        tia = ctx.get_candles(self.HEDGE, need)
        if not inj or not tia:
            return Signal.HOLD
        n = min(len(inj), len(tia))
        if n < need:
            return Signal.HOLD

        p = np.array([c.close for c in inj[-n:]], dtype=float)
        h = np.array([c.close for c in tia[-n:]], dtype=float)
        if np.any(p <= 0) or np.any(h <= 0):
            return Signal.HOLD

        lp = np.log(p)
        lh = np.log(h)
        w = self.window
        lp_w = lp[-w:]
        lh_w = lh[-w:]

        # rolling hedge ratio beta = cov(lp,lh)/var(lh) over the window
        var_h = float(np.var(lh_w))
        if var_h <= 0:
            return Signal.HOLD
        beta = float(np.cov(lp_w, lh_w)[0, 1] / var_h)

        spread = lp_w - beta * lh_w
        mu = float(np.mean(spread))
        sd = float(np.std(spread))
        if sd <= 0:
            return Signal.HOLD
        z = (spread[-1] - mu) / sd

        # desired state with hysteresis
        desired = self._pos
        if self._pos == 0:
            if z >= self.z_in:
                desired = -1   # INJ rich -> short INJ / long TIA
            elif z <= -self.z_in:
                desired = 1    # INJ cheap -> long INJ / short TIA
        else:
            if abs(z) <= self.z_out:
                desired = 0    # converged -> flatten

        if desired == self._pos:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD
        leg_notional = self.gross_frac * eq / 2.0
        pp = float(p[-1])
        ph = float(h[-1])

        # flatten existing legs first
        if self._pos != 0:
            ctx.close_position(self.PRIMARY)
            ctx.close_position(self.HEDGE)
            self._pos = 0

        if desired != 0:
            size_p = leg_notional / pp
            size_h = leg_notional / ph
            if size_p <= 0 or size_h <= 0:
                return Signal.HOLD
            if desired > 0:
                ctx.market_order(self.PRIMARY, Side.LONG, size_p)
                ctx.market_order(self.HEDGE, Side.SHORT, size_h)
            else:
                ctx.market_order(self.PRIMARY, Side.SHORT, size_p)
                ctx.market_order(self.HEDGE, Side.LONG, size_h)
            self._pos = desired

        return Signal.HOLD
