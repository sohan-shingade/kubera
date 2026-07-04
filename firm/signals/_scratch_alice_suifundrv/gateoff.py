"""Funding-confirmed overreaction reversion on SUI-PERP.

Hypothesis: SUI (Sui / Move-VM L1) is a thin, narrative-driven alt perp whose
price prints sharp 1-3h directional thrusts when retail/momentum flow piles into
an ecosystem-hype cycle. Most such thrusts are genuine trend and DON'T revert --
which is why a naive "fade every thrust" loses on alts (alts trend). The edge is
conditional: we fade a thrust ONLY when the perp's funding rate is simultaneously
at a crowded-positioning extreme relative to its own trailing history. High
funding + up-thrust means leveraged longs are paying up to chase the move (crowded
long, squeeze-prone); deeply negative funding + down-thrust means crowded shorts.
That co-occurrence is the signature of forced/over-levered flow that overshoots
fair value and mean-reverts as the crowded cohort unwinds over the following day.

Mechanism / participants: leveraged retail + momentum CTAs build the crowded side;
the funding rate is the price they pay to hold it. When funding spikes beyond its
trailing norm AT THE SAME TIME as a price thrust, the marginal buyer is fee-
insensitive momentum chasing, not informed flow -- a behavioral overshoot. Basis/
liquidation desks then lean against it over the funding cycle, producing the
reversion. The funding-z gate is what separates this from a naive price fade: it
only fires when positioning confirms the move is crowded.

Direct principled transfer of the approved sig_tiafundrv629 (TIA funding-confirmed
reversion). SUI and TIA share a participant base -- newer-L1 narrative perps,
leveraged retail, Hyperliquid funding on the hourly grid. Single-market, symmetric
long/short via ctx.market_order so we capture both the short-the-crowded-pump and
long-the-crowded-flush legs. Funding is used as a SIGNAL (trailing crowding gate),
single-market only -- safe per the bridge's single-market funding contract.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SuiFundingConfirmedReversion(Strategy):
    """Fade 3h SUI thrust only when trailing funding-z confirms crowding. Hold 24h."""

    def __init__(
        self,
        thrust_lb: int = 3,
        vol_lb: int = 168,
        z_thresh: float = 1.0,
        fund_lb: int = 336,
        fund_k: float = -999.0,
        hold: int = 24,
        capital_frac: float = 0.28,
    ):
        self.thrust_lb = thrust_lb
        self.vol_lb = vol_lb
        self.z_thresh = z_thresh
        self.fund_lb = fund_lb
        self.fund_k = fund_k
        self.hold = hold
        self.capital_frac = capital_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"SuiFundingConfirmedReversion(lb{self.thrust_lb}h,z{self.z_thresh},"
            f"fk{self.fund_k},H{self.hold}h)"
        )

    def reset(self) -> None:
        self._side = 0
        self._hold_left = 0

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

        need = max(self.vol_lb, self.fund_lb) + self.thrust_lb + 2
        if len(history) < need:
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))
        vol = rets[-self.vol_lb:].std()
        if vol <= 0:
            return Signal.HOLD
        thrust = rets[-self.thrust_lb:].sum()
        z = thrust / (vol * np.sqrt(self.thrust_lb))

        # Trailing funding crowding gate (single-market funding series).
        funding = ctx.get_funding_rates(candle.market, lookback=self.fund_lb + 2)
        if funding is None or len(funding) < self.fund_lb:
            return Signal.HOLD
        frates = np.array([f[1] for f in funding[-self.fund_lb:]], dtype=float)
        cur = float(funding[-1][1])
        fmu = frates.mean()
        fsd = frates.std()
        if fsd <= 0:
            return Signal.HOLD
        fz = (cur - fmu) / fsd

        target = 0
        if z > self.z_thresh and fz >= self.fund_k:
            target = -1          # up-thrust + crowded long -> short
        elif z < -self.z_thresh and fz <= -self.fund_k:
            target = 1           # down-thrust + crowded short -> long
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
