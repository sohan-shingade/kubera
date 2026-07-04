"""Dollar-neutral L2 pairs reversion: ARB-PERP vs OP-PERP.

ARB (Arbitrum) and OP (Optimism) are the two large Ethereum optimistic-rollup L2
tokens, driven by the same rollup thesis (L2 narrative, sequencer fees, sector
flows). Their log price-ratio is mean-reverting; idiosyncratic shocks to one chain
(an incentive program, a TVL migration, a one-sided unlock) push the ratio off
equilibrium and relative-value desks revert it gradually, bounded by mid-cap L2
borrow and desk attention. Trade the z-score of log(ARB/OP): short the rich / long
the cheap on entry, flatten on reversion (hysteresis). Decisions are taken once per
UTC day, aggregated in-strategy from the hourly feed, so re-runs at the bridge's
default hourly resolution are bit-identical. Dollar-neutral and cointegrated, so the
book is genuinely hedged (it does not take the unbounded factor risk a funding-level
carry book does).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class L2PairsReversion(Strategy):
    """z-score reversion of log(ARB/OP), dollar-neutral, daily decisions."""

    A = "ARB-PERP"
    B = "OP-PERP"

    def __init__(
        self,
        lookback_days: int = 60,
        entry_z: float = 2.0,
        exit_z: float = 0.5,
        gross_frac: float = 0.40,
    ):
        self.lookback_days = lookback_days
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.gross_frac = gross_frac
        self._last_day: Optional[int] = None
        self._state: int = 0  # +1 = long ARB/short OP, -1 = short ARB/long OP, 0 = flat

    @property
    def name(self) -> str:
        return (
            f"L2PairsReversion(N{self.lookback_days}d,"
            f"ze{self.entry_z:.1f},zx{self.exit_z:.1f})"
        )

    def reset(self) -> None:
        self._last_day = None
        self._state = 0

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _logratio_series(self, ctx, current_day: int) -> Optional[np.ndarray]:
        """Trailing log(ARB/OP) on a fixed calendar-day grid ending at the last
        completed UTC day. None if either name misses a day on the grid."""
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
        return np.array(row, dtype=float)

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        c = ctx.get_candles(market, lookback=1)
        if not c:
            return None
        return c[-1].close

    def _open_pair(self, ctx, arb_side: Side, op_side: Side) -> None:
        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / 2.0
        if leg_notional <= 0:
            return
        pa = self._latest_price(ctx, self.A)
        pb = self._latest_price(ctx, self.B)
        if pa is None or pb is None or pa <= 0 or pb <= 0:
            return
        ctx.market_order(self.A, arb_side, leg_notional / pa)
        ctx.market_order(self.B, op_side, leg_notional / pb)

    def _flatten(self, ctx) -> None:
        for m in (self.A, self.B):
            ctx.close_position(m)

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

        ser = self._logratio_series(ctx, current_day=day)
        if ser is None or len(ser) < self.lookback_days:
            return Signal.HOLD

        mu = float(ser.mean())
        sd = float(ser.std())
        if sd <= 0:
            return Signal.HOLD
        z = (ser[-1] - mu) / sd

        if self._state == 0:
            # Enter when the ratio is stretched.
            if z >= self.entry_z:
                # ARB rich vs OP -> short ARB / long OP
                self._open_pair(ctx, Side.SHORT, Side.LONG)
                self._state = -1
            elif z <= -self.entry_z:
                # ARB cheap vs OP -> long ARB / short OP
                self._open_pair(ctx, Side.LONG, Side.SHORT)
                self._state = 1
        else:
            # Exit on reversion through the inner band (hysteresis).
            if abs(z) <= self.exit_z:
                self._flatten(ctx)
                self._state = 0

        return Signal.HOLD
