"""WIF idiosyncratic-residual continuation vs liquid-alt basket, VOL-TARGETED.

Same residual-continuation engine as the approved AvaxBasketResidCont /
TiaBasketResidCont, applied to WIF-PERP, but the directional position is sized
by inverse realized volatility to a constant daily risk target (capped), instead
of a fixed notional. WIF is a meme token whose 2024 launch-era vol spikes blow a
fixed-notional position past the -20% drawdown rail; inverse-vol sizing de-levers
into those spikes and holds the path inside the rail without shrinking average
size enough to let the rf adjustment eat the edge (the render/avax precedent).
The SIGN is still the residual-continuation signal; vol-target is a risk overlay,
not a second alpha.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class WifBasketResidContVT(Strategy):
    """WIF residual continuation, inverse-vol sized to a daily risk target."""

    PRIMARY = "WIF-PERP"
    BASKET = ["ARB-PERP", "AVAX-PERP", "BNB-PERP", "DOGE-PERP",
              "LINK-PERP", "OP-PERP", "XRP-PERP"]
    MIN_BASKET = 4

    def __init__(
        self,
        beta_window: int = 168,
        formation: int = 18,
        hold: int = 24,
        z_threshold: float = 1.0,
        target_daily_vol: float = 0.015,
        max_frac: float = 0.30,
    ):
        self.beta_window = beta_window
        self.formation = formation
        self.hold = hold
        self.z_threshold = z_threshold
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1

    @property
    def name(self) -> str:
        return (
            f"WifBasketResidContVT(W{self.beta_window}h,F{self.formation}h,"
            f"H{self.hold}h,z{self.z_threshold:.2f},tv{self.target_daily_vol:.3f})"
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

    def _signal(self, ctx, current_hour: int):
        """Returns (direction in {-1,+1} or 0, inverse-vol target fraction)."""
        need = self.beta_window + self.formation + 2
        grid = list(range(current_hour - need, current_hour))
        lookback = need + 8

        prim_dc = self._hourly_closes(ctx.get_candles(self.PRIMARY, lookback=lookback))
        if any(h not in prim_dc for h in grid):
            return 0, 0.0
        prim_px = np.array([prim_dc[h] for h in grid], dtype=float)
        if np.any(prim_px <= 0):
            return 0, 0.0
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
            return 0, 0.0
        basket_ret = np.mean(np.vstack(basket_rows), axis=0)

        bc = basket_ret - basket_ret.mean()
        var_b = float(np.dot(bc, bc))
        if var_b <= 0.0:
            return 0, 0.0
        pc = prim_ret - prim_ret.mean()
        beta = float(np.dot(pc, bc) / var_b)

        resid = prim_ret - beta * basket_ret
        std_resid = float(np.std(resid))
        if std_resid <= 0.0:
            return 0, 0.0
        f = min(self.formation, resid.size)
        cum = float(np.sum(resid[-f:]))
        z = cum / (std_resid * np.sqrt(f))

        # inverse-vol sizing off the PRIMARY's own realized hourly vol over beta_window
        sub = prim_ret[-self.beta_window:]
        vol_h = float(np.std(sub))
        if vol_h <= 0.0:
            return 0, 0.0
        frac = self.target_daily_vol / (vol_h * np.sqrt(24.0))
        frac = max(0.0, min(self.max_frac, frac))

        if z > self.z_threshold:
            return +1, frac
        if z < -self.z_threshold:
            return -1, frac
        return 0, 0.0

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

        direction, frac = self._signal(ctx, current_hour=hour)
        if not direction or frac <= 0.0:
            return Signal.HOLD

        want = Side.LONG if direction > 0 else Side.SHORT
        price = self._latest_price(ctx, self.PRIMARY)
        equity = ctx.account.equity
        if price is None or price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = frac * equity
        ctx.market_order(self.PRIMARY, want, notional / price)
        self._hold_until = hour + self.hold - 1
        return Signal.HOLD
