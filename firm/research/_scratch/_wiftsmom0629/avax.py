"""Volatility-targeted time-series momentum on AVAX-PERP.

Hypothesis: AVAX (Avalanche) is a thin, retail-dominated memecoin perp whose price
trends persistently in BOTH directions. On the way up, reflexive momentum-chasing
retail flow extends moves because no informed seller leans against a meme; on the
way down, leverage-liquidation cascades extend the decline. The marginal trader is
fee-insensitive and momentum-following, so the SIGN of the trailing multi-day trend
is positively autocorrelated at the horizons that matter.

A naive single-name trend-follower dies because the in-sample bull regime and the
out-of-sample bear regime have very different volatility -- the bet size implicitly
scales with price level and one regime dominates the PnL, so the edge "flips" across
the IS/OOS boundary. The fix is volatility targeting: size = target_vol / realized_vol,
so the low-vol bull leg and the high-vol bear leg contribute comparably to the return
stream. That keeps the strategy long-trending in euphoria and short-trending in the
liquidation cascade with balanced risk, which is what lets a single-name meme trend
survive a regime change instead of sign-flipping.

Participants / frictions: momentum-chasing retail (behavioral stickiness) build the
crowded side; shorting a euphoric meme is borrow/career-risky so few pros lean against
it, leaving the down-leg to also trend (structural). Capacity is limited -- a meme perp
cannot absorb large size -- so professional trend-followers do not fully arbitrage it.

Single-market, symmetric long/short via ctx.market_order. No funding dependency (AVAX
has no cached HL funding and majors candles are corrupt, so this is deliberately a
pure price-trend strategy on a clean alt). Rebalanced on a fixed cadence to keep
turnover bounded while staying continuously deployed.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class WifVolTargetTSMOM(Strategy):
    """Sign-of-trend TSMOM on AVAX, position vol-scaled, rebalanced every `rebal` h."""

    def __init__(
        self,
        lookback: int = 336,
        vol_lb: int = 336,
        rebal: int = 24,
        target_vol: float = 0.02,
        max_frac: float = 0.2,
    ):
        self.lookback = lookback
        self.vol_lb = vol_lb
        self.rebal = rebal
        self.target_vol = target_vol
        self.max_frac = max_frac
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"WifVolTargetTSMOM(lb{self.lookback}h,vt{self.target_vol},"
            f"rb{self.rebal}h)"
        )

    def reset(self) -> None:
        self._side = 0          # -1 short, 0 flat, +1 long
        self._bar = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        self._bar += 1

        need = max(self.lookback, self.vol_lb) + 2
        if len(history) < need:
            return Signal.HOLD

        # Only act on rebalance bars.
        if self._bar % self.rebal != 0:
            return Signal.HOLD

        closes = np.array([c.close for c in history], dtype=float)
        rets = np.diff(np.log(closes))

        # Trend sign over lookback horizon (trailing only -- history[-1] is current).
        mom = np.log(closes[-1] / closes[-self.lookback - 1])
        desired = 1 if mom > 0 else -1

        # Vol target: hourly realized vol over vol_lb.
        vol = rets[-self.vol_lb:].std()
        if vol <= 0:
            return Signal.HOLD
        frac = self.target_vol / vol
        frac = float(min(self.max_frac, max(0.0, frac)))
        if frac <= 0:
            return Signal.HOLD

        # If side unchanged, leave the existing position (no churn).
        if desired == self._side:
            return Signal.HOLD

        # Flip / open: close any existing position, open the new side vol-scaled.
        if self._side != 0:
            ctx.close_position(candle.market)
        size = (ctx.account.cash * frac) / candle.close
        if size <= 0:
            self._side = 0
            return Signal.HOLD
        side = Side.LONG if desired == 1 else Side.SHORT
        ctx.market_order(candle.market, side, size)
        self._side = desired
        return Signal.HOLD
