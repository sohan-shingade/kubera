"""ETH efficiency-weighted vol-scaled momentum.

Always trade in the direction of trailing N-hour momentum on ETH-PERP, but
size the position by two orthogonal conviction factors:
  1. inverse realized vol (risk parity) — bigger when ETH is calm,
  2. Kaufman Efficiency Ratio (net move / path length over the same window) —
     bigger when the trend is *clean*, smaller in chop.
In high-ER regimes directional leverage/CTA flow dominates and price continues;
in low-ER chop the same momentum sign whipsaws and bleeds taker fees, so we
shrink (not flatten — flattening kills deployment) the position there. The ER
factor is orthogonal to the return sign and to the vol level.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthEffWeightedMom(Strategy):
    """Direction = sign(mom_Nh); size = vol_scale * ER_weight, always-in, on ETH-PERP."""

    EXEC_MARKET = "ETH-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        N: int = 336,              # momentum + ER + vol window (hours)
        er_ref: float = 0.10,      # ER at/above which conviction saturates to 1
        target_vol: float = 0.20,  # annualized vol target for the inverse-vol leg
        rebalance_band: float = 0.25,  # only re-trade if |target-current| >= band
        long_only: bool = True,
        gross_frac: float = 1.0,
    ):
        self.N = N
        self.er_ref = er_ref
        self.target_vol = target_vol
        self.rebalance_band = rebalance_band
        self.long_only = long_only
        self.gross_frac = gross_frac
        self._closes: deque = deque()
        self._pos_w: float = 0.0          # current signed exposure fraction
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return (
            f"EthEffWeightedMom(N{self.N}h,er{self.er_ref:g},"
            f"tv{self.target_vol:g},b{self.rebalance_band:g},{leg})"
        )

    def reset(self) -> None:
        self._closes = deque()
        self._pos_w = 0.0
        self._entry_ts = None

    def _target_weight(self) -> Optional[float]:
        cls = self._closes
        if len(cls) < self.N + 1:
            return None
        c = list(cls)
        last = c[-1]
        ref = c[-1 - self.N]
        mom = last - ref
        sgn = 1 if mom > 0 else (-1 if mom < 0 else 0)
        if sgn == 0:
            return 0.0
        # realized annualized vol of hourly log returns over N
        rs = [math.log(c[i] / c[i - 1]) for i in range(len(c) - self.N, len(c))]
        mu = sum(rs) / len(rs)
        var = sum((r - mu) ** 2 for r in rs) / len(rs)
        sd = var ** 0.5
        ann_vol = sd * (8760 ** 0.5)
        vscale = min(self.target_vol / ann_vol, 1.0) if ann_vol > 0 else 0.0
        # Kaufman efficiency ratio over N
        net = abs(last - ref)
        path = sum(abs(c[i] - c[i - 1]) for i in range(len(c) - self.N, len(c)))
        er = net / path if path > 0 else 0.0
        erw = min(er / self.er_ref, 1.0) if self.er_ref > 0 else 1.0
        w = sgn * vscale * erw * self.gross_frac
        if self.long_only and w < 0:
            w = 0.0
        # discretize to multiples of the band to suppress micro-rebalances
        step = self.rebalance_band
        w = round(w / step) * step
        return w

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        self._closes.append(candle.close)
        if len(self._closes) > self.N + 2:
            self._closes.popleft()
        tgt = self._target_weight()
        if tgt is None:
            return Signal.HOLD

        ts = candle.ts
        sign_flip = (tgt > 0) != (self._pos_w > 0) and (tgt != 0 and self._pos_w != 0)
        if abs(tgt - self._pos_w) < self.rebalance_band and not sign_flip:
            return Signal.HOLD
        # respect min-hold unless flipping sign
        if (
            self._pos_w != 0.0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.MIN_HOLD_HOURS * 3600
            and not sign_flip
        ):
            return Signal.HOLD

        price = candle.close
        if price <= 0:
            return Signal.HOLD
        # flatten then re-open to the new target weight
        if self._pos_w != 0.0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos_w = 0.0
        if abs(tgt) > 1e-9:
            size = abs(tgt) * ctx.account.equity / price
            if size > 0:
                side = Side.LONG if tgt > 0 else Side.SHORT
                ctx.market_order(self.EXEC_MARKET, side, size)
                self._pos_w = tgt
                self._entry_ts = ts
        else:
            self._entry_ts = None
        return Signal.HOLD
