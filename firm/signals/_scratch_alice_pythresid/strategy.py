"""PYTH-PERP idiosyncratic-residual continuation vs an equal-weight liquid-alt basket.

PYTH-PERP is residualized against an equal-weight basket of five clean-pyth
liquid alts (ARB/BNB/DOGE/LINK/XRP). We isolate PYTH's *daily* idiosyncratic
return (residual after hedging its rolling 60-day beta to the basket), accumulate
that residual over a short trailing window (3 days), and take a directional PYTH
position in the SAME direction as the dislocation (continuation), sized by
inverse realized vol to a constant daily-risk target so the drawdown stays inside
the 20% rail.

Mechanism (named friction, named participants): PYTH-PERP is the leverage vehicle
for Pyth-Network-specific catalysts (oracle-integration announcements, token
unlocks/staking-reward changes, governance and new-feed listings). When a fund
rotates its PYTH sleeve on one of these single-name catalysts, the parent order
is worked in child tranches over a multi-day window, pushing PYTH beyond what its
alt-complex beta explains and opening an idiosyncratic residual. The delta-neutral
single-name basis cohort (Wintermute/GSR/HLP) that would arb the residual flat
cannot distinguish an informed parent order from noise inside the execution
window and is per-desk inventory-capped on a mid-cap name, so it supplies
liquidity slowly; the residual PERSISTS for ~a few days rather than snapping back.
This is single-name idiosyncratic flow, NOT a directional bet on PYTH or on the
alt complex (the basket beta is hedged out of the timing signal).

Both legs contribute (long AND short). It is a DAILY-horizon construction
(60-day beta, 3-day formation, daily re-decision), deliberately different in
factor/horizon from the hourly single-name residual book, so its return stream is
idiosyncratic-by-construction and adds breadth rather than duplicating it.

Construction notes (reproducibility):
- The strategy is CLOCK-INDEPENDENT and RESOLUTION-ROBUST: it samples one close
  per UTC day (`ts // 86400`, last bar of the day wins) from `ctx.get_candles`,
  gates exactly one decision per UTC day, and uses only COMPLETED prior days. It
  therefore produces the same daily decisions whether the engine feeds it hourly
  or daily bars, and regardless of which market it selects as primary.
- BTC/ETH/SOL are deliberately EXCLUDED from the basket: their candle rows carry
  a 4-venue duplicate that poisons a price stream and (being longer) would hijack
  the engine's primary-market pick. Every market used here is single-venue pyth,
  and a defensive venue=='pyth' filter is applied anyway.
- Position is re-decided once per UTC day and reached by trading only the DELTA
  to the target (flip => flatten then re-open), so fills are deterministic.
"""

from typing import Dict, List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class PythBasketResidContDaily(Strategy):
    """Directional PYTH timed by daily continuation of its idiosyncratic residual."""

    PRIMARY = "PYTH-PERP"
    BASKET = ["ARB-PERP", "BNB-PERP", "DOGE-PERP", "LINK-PERP", "XRP-PERP"]
    MIN_BASKET = 3  # need this many basket names present to compute the factor
    SEC_PER_DAY = 86400

    def __init__(
        self,
        beta_window: int = 60,        # days of rolling beta / residual estimation
        formation: int = 3,           # days of trailing residual accumulation
        rv_window: int = 20,          # days of realized vol for inverse-vol sizing
        target_daily_vol: float = 0.012,
        max_lev: float = 1.5,
    ):
        self.beta_window = beta_window
        self.formation = formation
        self.rv_window = rv_window
        self.target_daily_vol = target_daily_vol
        self.max_lev = max_lev
        self._last_day: Optional[int] = None
        self._cur_lev: float = 0.0    # signed leverage fraction currently held

    @property
    def name(self) -> str:
        return (
            f"PythBasketResidContDaily(W{self.beta_window}d,F{self.formation}d,"
            f"rv{self.rv_window}d,tv{self.target_daily_vol:.3f},L{self.max_lev:.1f})"
        )

    def reset(self) -> None:
        self._last_day = None
        self._cur_lev = 0.0

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        """UTC-day index -> pyth close of that day (last bar of the day wins)."""
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // self.SEC_PER_DAY] = c.close
        return out

    @staticmethod
    def _returns(closes: List[float]) -> List[float]:
        out: List[float] = []
        for a, b in zip(closes[:-1], closes[1:]):
            if a > 0 and b > 0:
                out.append(math.log(b / a))
            else:
                out.append(0.0)
        return out

    @staticmethod
    def _std(xs: List[float]) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        m = sum(xs) / n
        return (sum((x - m) ** 2 for x in xs) / n) ** 0.5

    def _target_lev(self, ctx, current_day: int) -> Optional[float]:
        """Signed leverage fraction for the upcoming day, or None if not enough data."""
        # completed days strictly before current_day; need beta_window returns + 1
        need_days = self.beta_window + 2
        # generous lookback in BARS: covers hourly (need_days*~26) and daily feeds.
        lookback = (need_days + self.rv_window + 8) * 26

        prim_dc = self._daily_closes(ctx.get_candles(self.PRIMARY, lookback=lookback))
        comp = sorted(d for d in prim_dc if d < current_day)
        if len(comp) < need_days:
            return None
        grid = comp[-need_days:]
        prim_px = [prim_dc[d] for d in grid]
        if any(p <= 0 for p in prim_px):
            return None
        prim_ret = self._returns(prim_px)  # need_days-1 returns

        # basket return = mean over present names of per-day log returns on the SAME grid
        basket_rows: List[List[float]] = []
        for m in self.BASKET:
            dc = self._daily_closes(ctx.get_candles(m, lookback=lookback))
            if any(d not in dc for d in grid):
                continue
            px = [dc[d] for d in grid]
            if any(p <= 0 for p in px):
                continue
            basket_rows.append(self._returns(px))
        if len(basket_rows) < self.MIN_BASKET:
            return None
        k = len(prim_ret)
        basket_ret = [
            sum(row[j] for row in basket_rows) / len(basket_rows) for j in range(k)
        ]

        # rolling beta of PYTH to basket over the most recent beta_window returns
        W = min(self.beta_window, k)
        x = basket_ret[-W:]
        y = prim_ret[-W:]
        mx = sum(x) / W
        my = sum(y) / W
        var_b = sum((xi - mx) ** 2 for xi in x)
        if var_b <= 0.0:
            return None
        cov = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
        beta = cov / var_b

        resid = [yi - beta * xi for xi, yi in zip(x, y)]
        std_resid = self._std(resid)
        if std_resid <= 0.0:
            return None
        f = min(self.formation, len(resid))
        cum = sum(resid[-f:])
        z = cum / (std_resid * math.sqrt(f))
        sign = 1.0 if z > 0 else (-1.0 if z < 0 else 0.0)
        if sign == 0.0:
            return 0.0

        rv = self._std(prim_ret[-self.rv_window:])
        if rv <= 0.0:
            return None
        lev = min(self.max_lev, self.target_daily_vol / rv)
        return sign * lev

    def _latest_price(self, ctx) -> Optional[float]:
        candles = [c for c in ctx.get_candles(self.PRIMARY, lookback=2)
                   if getattr(c, "venue", "pyth") == "pyth"]
        if not candles:
            return None
        return candles[-1].close

    def _rebalance_to(self, target_lev: float, ctx) -> None:
        price = self._latest_price(ctx)
        equity = ctx.account.equity
        if price is None or price <= 0 or equity <= 0:
            return
        cur = self._cur_lev
        # flip (or pass through flat): flatten then re-open clean
        if (cur > 0 and target_lev <= 0) or (cur < 0 and target_lev >= 0):
            if cur != 0.0:
                ctx.close_position(self.PRIMARY)
            self._cur_lev = 0.0
            cur = 0.0
        delta = target_lev - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * equity / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.PRIMARY, side, size)
        self._cur_lev = target_lev

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = candle.ts // self.SEC_PER_DAY
        if self._last_day is not None and day == self._last_day:
            return Signal.HOLD  # one decision per UTC day
        self._last_day = day

        target = self._target_lev(ctx, current_day=day)
        if target is None:
            return Signal.HOLD  # warmup / insufficient data: hold current position
        self._rebalance_to(target, ctx)
        return Signal.HOLD
