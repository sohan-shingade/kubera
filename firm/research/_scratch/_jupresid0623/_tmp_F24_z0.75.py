"""JUP idiosyncratic-residual continuation vs an equal-weight liquid-alt basket.

JUP-PERP (Jupiter, the Solana DEX-aggregator / launchpad governance token) is
residualized against an equal-weight basket of clean-pyth liquid alts
(ARB/AVAX/BNB/DOGE/LINK/OP/XRP). We isolate JUP's hourly idiosyncratic return
(residual after hedging its rolling beta to the basket), accumulate that residual
over a short trailing window, and take a JUP position in the SAME direction as the
dislocation (continuation).

Mechanism: JUP single-name flow (LFG/launchpad cohort rotations, the active
quarterly unlock calendar, Jupiter buyback-and-burn announcements, Solana-DeFi
listing waves) arrives as a sequence of child orders that Hyperliquid market-makers
cannot distinguish from market beta inside the execution window. The idiosyncratic
move keeps going for ~a day before the slow cohort of cross-venue arbs and basis
desks fully absorbs it, because JUP carries a large unlock-overhang float and a
costly perp short to carry against the move (limits-to-arbitrage). Because the
signal is the residual AFTER removing the common alt factor, it is near-orthogonal
to the beta/calendar/funding books and to the existing single-name residual
instances on other names.

Reproducibility notes (mirror the approved AvaxBasketResidCont / TiaBasketResidCont):
- Hourly bars, CLOCK-INDEPENDENT: uses candle.ts only to gate one decision per
  UTC hour; all prices via ctx.get_candles, so behaviour is identical regardless
  of which market the engine picks as primary.
- BTC/ETH/SOL excluded (4-venue candle dup poisons a stream); every basket name
  is single-venue pyth and a defensive venue=='pyth' filter is applied anyway.
- JUP is NOT in the basket (no self-inclusion in the factor).
- Hold gated by timestamp (distinct UTC hours), not call count.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class JupBasketResidCont(Strategy):
    """Directional JUP timed by continuation of its idiosyncratic residual."""

    PRIMARY = "JUP-PERP"
    BASKET = ["ARB-PERP", "AVAX-PERP", "BNB-PERP", "DOGE-PERP",
              "LINK-PERP", "OP-PERP", "XRP-PERP"]
    MIN_BASKET = 4

    def __init__(
        self,
        beta_window: int = 168,
        formation: int = 24,
        hold: int = 24,
        z_threshold: float = 0.75,
        gross_frac: float = 0.30,
    ):
        self.beta_window = beta_window
        self.formation = formation
        self.hold = hold
        self.z_threshold = z_threshold
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1

    @property
    def name(self) -> str:
        return (
            f"JupBasketResidCont(W{self.beta_window}h,F{self.formation}h,"
            f"H{self.hold}h,z{self.z_threshold:.2f})"
        )

    def reset(self) -> None:
        self._last_hour = None
        self._hold_until = -1

    def _hourly_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 3600] = c.close
        return out

    def _resid_target(self, ctx, current_hour: int) -> Optional[int]:
        need = self.beta_window + self.formation + 2
        grid = list(range(current_hour - need, current_hour))
        lookback = need + 8

        prim_dc = self._hourly_closes(ctx.get_candles(self.PRIMARY, lookback=lookback))
        if any(h not in prim_dc for h in grid):
            return None
        prim_px = np.array([prim_dc[h] for h in grid], dtype=float)
        if np.any(prim_px <= 0):
            return None
        prim_ret = np.diff(np.log(prim_px))

        basket_rows: List[np.ndarray] = []
        for m in self.BASKET:
            dc = self._hourly_closes(ctx.get_candles(m, lookback=lookback))
            if any(h not in dc for h in grid):
                continue
            px = np.array([dc[h] for h in grid], dtype=float)
            if np.any(px <= 0):
                continue
            basket_rows.append(np.diff(np.log(px)))
        if len(basket_rows) < self.MIN_BASKET:
            return None
        basket_ret = np.mean(np.vstack(basket_rows), axis=0)

        bc = basket_ret - basket_ret.mean()
        var_b = float(np.dot(bc, bc))
        if var_b <= 0.0:
            return None
        pc = prim_ret - prim_ret.mean()
        beta = float(np.dot(pc, bc) / var_b)

        resid = prim_ret - beta * basket_ret
        std_resid = float(np.std(resid))
        if std_resid <= 0.0:
            return None
        f = min(self.formation, resid.size)
        cum = float(np.sum(resid[-f:]))
        z = cum / (std_resid * np.sqrt(f))

        if z > self.z_threshold:
            return +1
        if z < -self.z_threshold:
            return -1
        return 0

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = [c for c in ctx.get_candles(market, lookback=2)
                   if getattr(c, "venue", "pyth") == "pyth"]
        if not candles:
            return None
        return candles[-1].close

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD
        self._last_hour = hour

        cur_side: Optional[Side] = None
        for pos in list(ctx.positions):
            if pos.market == self.PRIMARY:
                cur_side = pos.side

        if hour <= self._hold_until:
            return Signal.HOLD

        if cur_side is not None:
            ctx.close_position(self.PRIMARY)
            cur_side = None

        target = self._resid_target(ctx, current_hour=hour)
        if not target:
            return Signal.HOLD

        want = Side.LONG if target > 0 else Side.SHORT
        price = self._latest_price(ctx, self.PRIMARY)
        equity = ctx.account.equity
        if price is None or price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = self.gross_frac * equity
        ctx.market_order(self.PRIMARY, want, notional / price)
        self._hold_until = hour + self.hold - 1
        return Signal.HOLD
