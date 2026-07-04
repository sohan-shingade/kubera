"""Continuously-deployed L2 stat-arb: ARB-PERP vs OP-PERP, dollar-neutral.

ARB (Arbitrum) and OP (Optimism) are the two large Ethereum optimistic-rollup L2
tokens, driven by the same rollup thesis (L2 narrative, sequencer fees, sector
flows). Their log price-ratio is mean-reverting; idiosyncratic shocks to one chain
(an incentive program, a TVL migration, a one-sided unlock) push the ratio off
equilibrium, and relative-value desks revert it gradually, bounded by mid-cap L2
borrow and desk attention. Rather than a sparse z-band entry, this holds a
CONTINUOUS dollar-neutral position sized to the negative z-score of log(ARB/OP):
long-the-cheap / short-the-rich every day, scaled by how stretched the ratio is and
re-sized as it reverts. The book is therefore deployed essentially all the time
(real turnover, many fills) while staying market-neutral and bounded (cointegrated
pair, not the unbounded factor risk a funding-level carry book carries). Decisions
are taken once per UTC day, aggregated in-strategy from the hourly feed, so re-runs
at the bridge's default hourly resolution are bit-identical.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class L2StatArbContinuous(Strategy):
    """Continuous dollar-neutral position in ARB/OP sized to -z of log(ARB/OP)."""

    A = "ARB-PERP"
    B = "OP-PERP"

    def __init__(
        self,
        lookback_days: int = 60,
        z_scale: float = 2.0,     # z at which a leg reaches full gross_frac/2
        gross_frac: float = 0.40,
        deadband: float = 0.10,   # min |target change| (frac of equity) to retrade a leg
    ):
        self.lookback_days = lookback_days
        self.z_scale = z_scale
        self.gross_frac = gross_frac
        self.deadband = deadband
        self._last_day: Optional[int] = None
        # signed target fraction of equity per leg (ARB leg; OP leg is the negative)
        self._cur_arb_frac: float = 0.0

    @property
    def name(self) -> str:
        return f"L2StatArbContinuous(N{self.lookback_days}d,zs{self.z_scale:.1f})"

    def reset(self) -> None:
        self._last_day = None
        self._cur_arb_frac = 0.0

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _zscore(self, ctx, current_day: int) -> Optional[float]:
        need = self.lookback_days + 1
        grid = list(range(current_day - need, current_day))
        lookback_hours = (need + 5) * 24
        ca = ctx.get_candles(self.A, lookback=lookback_hours)
        cb = ctx.get_candles(self.B, lookback=lookback_hours)
        if not ca or not cb:
            return None
        da = self._daily_closes(ca)
        db = self._daily_closes(cb)
        if any(d not in da or d not in db for d in grid):
            return None
        row = []
        for d in grid:
            pa, pb = da[d], db[d]
            if pa <= 0 or pb <= 0:
                return None
            row.append(np.log(pa) - np.log(pb))
        ser = np.array(row, dtype=float)
        mu = float(ser.mean())
        sd = float(ser.std())
        if sd <= 0:
            return None
        return (ser[-1] - mu) / sd

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        c = ctx.get_candles(market, lookback=1)
        if not c:
            return None
        return c[-1].close

    def _set_leg(self, ctx, market: str, target_frac: float, cur_frac: float) -> None:
        """Move one leg from cur_frac to target_frac (signed fraction of equity)."""
        if abs(target_frac - cur_frac) < self.deadband:
            return
        price = self._latest_price(ctx, market)
        eq = ctx.account.equity
        if price is None or price <= 0 or eq <= 0:
            return
        # Flatten if crossing through / to zero, then re-open clean.
        if (cur_frac > 0 and target_frac <= 0) or (cur_frac < 0 and target_frac >= 0):
            ctx.close_position(market)
            cur_frac = 0.0
        delta = target_frac - cur_frac
        if abs(delta) < 1e-9:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(market, side, size)

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = candle.ts // 86400
        if self._last_day is not None and day == self._last_day:
            return Signal.HOLD
        self._last_day = day

        z = self._zscore(ctx, current_day=day)
        if z is None:
            return Signal.HOLD

        leg_cap = self.gross_frac / 2.0
        # negative z -> ARB cheap -> long ARB; positive z -> ARB rich -> short ARB.
        arb_target = max(-leg_cap, min(leg_cap, -z / self.z_scale * leg_cap))
        op_cur = -self._cur_arb_frac
        op_target = -arb_target

        self._set_leg(ctx, self.A, arb_target, self._cur_arb_frac)
        self._set_leg(ctx, self.B, op_target, op_cur)
        self._cur_arb_frac = arb_target
        return Signal.HOLD
