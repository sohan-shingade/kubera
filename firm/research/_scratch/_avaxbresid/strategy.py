"""AVAX idiosyncratic-residual continuation vs an equal-weight liquid-alt basket.

AVAX-PERP is residualized against an equal-weight basket of five clean-pyth
liquid alts (ARB/BNB/DOGE/LINK/XRP). We isolate AVAX's hourly idiosyncratic
return (residual after hedging its rolling 168h beta to the basket), accumulate
that residual over a short trailing window, and take a directional AVAX position
in the SAME direction as the dislocation (continuation): single-name thematic
flow into AVAX (validator/airdrop/listing chatter, Avalanche-ecosystem rotation)
arrives as a sequence of child orders that HL market-makers cannot distinguish
from market beta inside the execution window, so the idiosyncratic move keeps
going for ~a day before fully absorbed.

Construction notes (reproducibility):
- Hourly bars. The strategy is CLOCK-INDEPENDENT: it uses `candle.ts` only to
  gate one decision per UTC hour and pulls every price series via
  `ctx.get_candles`, so it behaves identically regardless of which market the
  engine selects as primary.
- BTC/ETH/SOL are deliberately EXCLUDED from the basket: their candle rows carry
  a 4-venue duplicate that poisons a price stream. Every market used here is
  single-venue pyth, and a defensive venue=='pyth' filter is applied anyway.
- The hold is gated by timestamp (24 distinct hours), not by call count, so a
  duplicated primary bar cannot corrupt the holding clock.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxBasketResidCont(Strategy):
    """Directional AVAX timed by continuation of its idiosyncratic residual."""

    PRIMARY = "AVAX-PERP"
    BASKET = ["ARB-PERP", "BNB-PERP", "DOGE-PERP", "LINK-PERP", "XRP-PERP"]
    MIN_BASKET = 3  # need this many basket names present to compute the factor

    def __init__(
        self,
        beta_window: int = 168,   # hours of rolling beta / residual-std estimation
        formation: int = 18,      # hours of trailing residual accumulation
        hold: int = 24,           # hours to hold after entry
        z_threshold: float = 1.5,
        gross_frac: float = 0.40,
    ):
        self.beta_window = beta_window
        self.formation = formation
        self.hold = hold
        self.z_threshold = z_threshold
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1  # hour-index through which we keep the position

    @property
    def name(self) -> str:
        return (
            f"AvaxBasketResidCont(W{self.beta_window}h,F{self.formation}h,"
            f"H{self.hold}h,z{self.z_threshold:.1f})"
        )

    def reset(self) -> None:
        self._last_hour = None
        self._hold_until = -1

    # --- helpers ---

    def _hourly_closes(self, candles: List[Candle]) -> Dict[int, float]:
        """UTC-hour index -> pyth close of that hour (deduped across venues)."""
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 3600] = c.close
        return out

    def _resid_target(self, ctx, current_hour: int) -> Optional[int]:
        """+1 long / -1 short / 0 flat from AVAX's trailing residual z-score."""
        need = self.beta_window + self.formation + 2
        grid = list(range(current_hour - need, current_hour))  # completed hours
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

        # rolling beta of AVAX to basket over the estimation window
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

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD  # one decision per UTC hour
        self._last_hour = hour

        cur_side: Optional[Side] = None
        for pos in list(ctx.positions):
            if pos.market == self.PRIMARY:
                cur_side = pos.side

        # still inside the hold window -> keep whatever we have
        if hour <= self._hold_until:
            return Signal.HOLD

        # hold expired: flatten before re-deciding
        if cur_side is not None:
            ctx.close_position(self.PRIMARY)
            cur_side = None

        target = self._resid_target(ctx, current_hour=hour)
        if not target:  # None or 0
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
