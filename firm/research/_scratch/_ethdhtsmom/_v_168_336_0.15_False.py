"""ETH dual-horizon vol-targeted time-series momentum (long + short).

Direction comes from the 2-week (slow) trend on ETH-PERP, but a position is
only opened when the 1-week (fast) trend *agrees* in sign. Disagreement = chop,
so we flatten. Size is set by inverse realized vol (vol-targeting), so the
position is bigger when ETH is calm and smaller in turbulence. Both legs trade:
we go short on confirmed downtrends, not just long on uptrends.

Mechanism: TSMOM under-reaction (Moskowitz-Ooi-Pedersen). Trend-following CTA /
leverage-seeking retail flow accretes over multi-week windows and price
under-reacts to it; the dual-horizon agreement gate strips out the whipsaw that
kills single-horizon momentum and bleeds taker fees. Vol-targeting keeps the
risk contribution roughly constant so the Sharpe isn't dominated by a few
high-vol weeks. The short leg captures the symmetric downtrend premium that a
long-only book leaves on the table.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthDualHorizonTsMom(Strategy):
    """Dir = sign(mom_Ns) gated by sign(mom_Nf) agreement; size = inverse-vol, on ETH-PERP."""

    EXEC_MARKET = "ETH-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        n_fast: int = 168,          # fast confirmation window (hours)
        n_slow: int = 336,          # slow direction window (hours)
        target_vol: float = 0.15,   # annualized vol target for inverse-vol sizing
        rebalance_band: float = 0.25,
        long_only: bool = False,
        gross_frac: float = 1.0,
    ):
        self.n_fast = n_fast
        self.n_slow = n_slow
        self.target_vol = target_vol
        self.rebalance_band = rebalance_band
        self.long_only = long_only
        self.gross_frac = gross_frac
        self._closes: deque = deque()
        self._pos_w: float = 0.0
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return (
            f"EthDualHorizonTsMom(nf{self.n_fast}h,ns{self.n_slow}h,"
            f"tv{self.target_vol:g},b{self.rebalance_band:g},{leg})"
        )

    def reset(self) -> None:
        self._closes = deque()
        self._pos_w = 0.0
        self._entry_ts = None

    @property
    def _maxwin(self) -> int:
        return max(self.n_fast, self.n_slow)

    def _target_weight(self) -> Optional[float]:
        cls = self._closes
        if len(cls) < self._maxwin + 1:
            return None
        c = list(cls)
        last = c[-1]
        slow_ref = c[-1 - self.n_slow]
        fast_ref = c[-1 - self.n_fast]
        slow_mom = last - slow_ref
        fast_mom = last - fast_ref
        s_slow = 1 if slow_mom > 0 else (-1 if slow_mom < 0 else 0)
        s_fast = 1 if fast_mom > 0 else (-1 if fast_mom < 0 else 0)
        # dual-horizon agreement gate: only trade when both horizons agree
        if s_slow == 0 or s_slow != s_fast:
            return 0.0
        sgn = s_slow
        # realized annualized vol of hourly log returns over the slow window
        rs = [math.log(c[i] / c[i - 1]) for i in range(len(c) - self.n_slow, len(c))]
        mu = sum(rs) / len(rs)
        var = sum((r - mu) ** 2 for r in rs) / len(rs)
        sd = var ** 0.5
        ann_vol = sd * (8760 ** 0.5)
        vscale = min(self.target_vol / ann_vol, 1.0) if ann_vol > 0 else 0.0
        w = sgn * vscale * self.gross_frac
        if self.long_only and w < 0:
            w = 0.0
        step = self.rebalance_band
        w = round(w / step) * step
        return w

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        self._closes.append(candle.close)
        if len(self._closes) > self._maxwin + 2:
            self._closes.popleft()
        tgt = self._target_weight()
        if tgt is None:
            return Signal.HOLD

        ts = candle.ts
        sign_flip = (tgt > 0) != (self._pos_w > 0) and (tgt != 0 and self._pos_w != 0)
        if abs(tgt - self._pos_w) < self.rebalance_band and not sign_flip:
            return Signal.HOLD
        # respect min-hold unless flipping sign or flattening
        if (
            self._pos_w != 0.0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.MIN_HOLD_HOURS * 3600
            and not sign_flip
            and tgt != 0.0
        ):
            return Signal.HOLD

        price = candle.close
        if price <= 0:
            return Signal.HOLD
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
