"""Dollar-neutral relative-momentum pair: long SUI-PERP / short BTC-PERP (or the
mirror), sized so the two legs carry equal dollar notional.

Mechanism. SUI is a high-beta L1 whose price is driven by a Solana-Move-ecosystem
narrative cycle (incentive seasons, DeFi-TVL migrations, validator/airdrop events)
that is largely orthogonal to BTC's macro-liquidity beta. Over multi-week horizons
that idiosyncratic narrative produces a persistent relative trend: when SUI has been
out-running BTC for two weeks the ecosystem-rotation flow (cross-margin desks and
narrative-chasing retail on Hyperliquid) keeps adding on the same side faster than
relative-value desks can fade it, because mid-cap-alt borrow and desk attention are
capacity-constrained. We hold the SUI-minus-BTC leg in the direction of the trailing
14-day relative return and refresh the decision once per UTC day. Because the book is
dollar-neutral the position carries no net market beta — so the signal's sign does
not depend on whether the sample window is a BTC bull or bear regime, which is the
single most common reason directional crypto strategies sign-flip out of sample.

Why it persists. Capacity + attention. The relative-value desks that would arbitrage
a two-week SUI/BTC dislocation are constrained by mid-cap perp depth and by the fact
that SUI's idiosyncratic flow can keep trending faster than they can size into the
fade; meanwhile the marginal flow-adder (narrative retail) is behaviorally
momentum-chasing, not contrarian. The edge is a relative-momentum risk premium, not a
mispricing that a single large desk can close in one funding cycle.

Implementation notes for reproducibility. All decisions are taken once per completed
UTC day, aggregated in-strategy from the hourly feed, so a re-run at the bridge's
default hourly resolution is bit-identical. BTC-PERP has overlapping multi-venue rows
in the store (pyth/gate/okx/hyperliquid) for the recent period; every price helper
filters to the pyth venue only so the relative return is computed against a single,
consistent price source regardless of how the engine interleaves venues.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SuiBtcRelMom(Strategy):
    """Dollar-neutral 14-day relative-momentum: SUI-PERP vs BTC-PERP, daily decisions."""

    A = "SUI-PERP"   # idiosyncratic leg
    B = "BTC-PERP"   # beta hedge leg

    def __init__(
        self,
        lookback_days: int = 14,
        hold_days: int = 1,
        gross_frac: float = 0.40,
    ):
        self.lookback_days = lookback_days
        self.hold_days = hold_days
        self.gross_frac = gross_frac
        self._last_day: Optional[int] = None
        self._days_since_rebal: int = 0
        self._state: int = 0  # +1 = long SUI/short BTC, -1 = short SUI/long BTC, 0 = flat

    @property
    def name(self) -> str:
        return (
            f"SuiBtcRelMom(W{self.lookback_days}d,"
            f"H{self.hold_days}d,g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_day = None
        self._days_since_rebal = 0
        self._state = 0

    # --- helpers ---

    @staticmethod
    def _is_pyth(c: Candle) -> bool:
        return getattr(c, "venue", "pyth") == "pyth"

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        """Last-close-per-UTC-day from the Pyth price stream only.

        BTC-PERP carries overlapping multi-venue rows (pyth/gate/okx/hyperliquid)
        in the recent period; keeping only the pyth venue makes the relative
        return deterministic and venue-consistent. Within the pyth stream the
        last row of a day (ascending ts) is that day's close."""
        out: Dict[int, float] = {}
        for c in candles:
            if not self._is_pyth(c):
                continue
            out[c.ts // 86400] = c.close
        return out

    def _rel_return(self, ctx, current_day: int) -> Optional[float]:
        """Trailing lookback_days relative log-return of A vs B, on a fixed
        calendar-day grid ending at the last completed UTC day."""
        need = self.lookback_days + 1
        grid = list(range(current_day - need, current_day))
        lookback_hours = (need + 6) * 24
        ca = ctx.get_candles(self.A, lookback=lookback_hours)
        cb = ctx.get_candles(self.B, lookback=lookback_hours)
        if not ca or not cb:
            return None
        da = self._daily_closes(ca)
        db = self._daily_closes(cb)
        if any(d not in da or d not in db for d in grid):
            return None
        pa0, pa1 = da[grid[0]], da[grid[-1]]
        pb0, pb1 = db[grid[0]], db[grid[-1]]
        if min(pa0, pa1, pb0, pb1) <= 0:
            return None
        return (np.log(pa1) - np.log(pa0)) - (np.log(pb1) - np.log(pb0))

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        """Most-recent pyth close for `market` (skip non-pyth duplicate rows)."""
        c = ctx.get_candles(market, lookback=8)
        if not c:
            return None
        for cc in reversed(c):
            if self._is_pyth(cc) and cc.close > 0:
                return cc.close
        return None

    def _open_pair(self, ctx, a_side: Side, b_side: Side) -> None:
        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / 2.0
        if leg_notional <= 0:
            return
        pa = self._latest_price(ctx, self.A)
        pb = self._latest_price(ctx, self.B)
        if pa is None or pb is None or pa <= 0 or pb <= 0:
            return
        ctx.market_order(self.A, a_side, leg_notional / pa)
        ctx.market_order(self.B, b_side, leg_notional / pb)

    def _flatten(self, ctx) -> None:
        for m in (self.A, self.B):
            ctx.close_position(m)

    def _set_position(self, ctx, target: int) -> None:
        if target == self._state:
            return
        self._flatten(ctx)
        if target == 1:
            self._open_pair(ctx, Side.LONG, Side.SHORT)   # long SUI / short BTC
        elif target == -1:
            self._open_pair(ctx, Side.SHORT, Side.LONG)   # short SUI / long BTC
        self._state = target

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

        # Rebalance only every hold_days completed UTC days.
        self._days_since_rebal += 1
        if self._state != 0 and self._days_since_rebal < self.hold_days:
            return Signal.HOLD
        self._days_since_rebal = 0

        rr = self._rel_return(ctx, current_day=day)
        if rr is None:
            return Signal.HOLD

        target = 1 if rr > 0 else -1
        self._set_position(ctx, target)
        return Signal.HOLD
