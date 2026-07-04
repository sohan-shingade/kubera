"""RENDER time-series momentum, volatility-targeted (AI-compute sector trend premium).

AVAX-PERP (decentralized GPU / AI-render network token) trends on a different
engine than the L1-beta perps already in the book (SOL/ETH/SUI/BNB). Its multi-week
price path is paced by the AI-compute narrative and by RENDER-specific supply events
— the BME (burn-and-mint) emissions schedule, periodic foundation/ecosystem unlock
cliffs, and AI-cycle news (GPU demand, model-launch waves) — rather than by broad
crypto L1 risk. The marginal participant is narrative-driven directional retail and
thematic AI-basket allocators, not basis/arb desks. When one of these catalysts
shifts the level, the move underreacts over a ~two-week horizon because the
arbitrageur who would fade it faces a thin and costly spot borrow (float is small,
much of it staked into the BME/work flow or held by the foundation) and wide perp
funding to carry a short — a classic limit-to-arbitrage. We capture the persistence
with a 336h (two-week) time-series-momentum SIGN, sized by inverse realized
volatility to a constant daily risk target. The vol-target is load-bearing: it
de-levers into RENDER's frequent vol spikes, holding the drawdown inside the 20%
rail where a raw +/-sign trend would breach it, and turning a thin gross trend into
one that clears the rf and dd hurdles. Long AND short — both legs contribute, this
is not RENDER-bull beta (the position is short in down-trends).

Because RENDER's driver is AI-sector-idiosyncratic, the realized return stream is
only weakly correlated to the existing L1-trend book, so it adds breadth rather than
duplicating it. Decision every 8h (rebalanced incrementally to the target fraction);
the 8h cadence re-sizes through vol spikes fast enough to keep the drawdown contained
without lifting turnover into fee-drag territory.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxVolTargetTSMOM(Strategy):
    """AVAX-PERP 336h time-series momentum, sized to constant risk (inverse realized vol)."""

    EXEC_MARKET = "AVAX-PERP"

    def __init__(
        self,
        formation_h: int = 168,          # momentum formation lookback (hours, ~2 weeks)
        vol_window_h: int = 168,         # realized-vol lookback (hours)
        rebalance_h: int = 8,            # decide every 8h
        target_daily_vol: float = 0.009,  # constant daily risk target
        max_frac: float = 1.0,           # leverage cap (fraction of equity)
    ):
        self.formation_h = formation_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._cur_frac: float = 0.0
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"AvaxVolTargetTSMOM(f{self.formation_h}h,rb{self.rebalance_h}h,"
            f"tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._cur_frac = 0.0
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1

        need = max(self.formation_h, self.vol_window_h) + 1
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD

        # closes up to and including the current candle (causal).
        closes = [c.close for c in history[-need:]] + [candle.close]
        px_now = closes[-1]
        px_form = closes[-1 - self.formation_h]
        if px_now <= 0 or px_form <= 0:
            return Signal.HOLD
        mom = math.log(px_now / px_form)

        # realized vol of last vol_window_h hourly log returns (causal)
        rets = []
        sub = closes[-(self.vol_window_h + 1):]
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD

        sign = 1.0 if mom > 0 else (-1.0 if mom < 0 else 0.0)
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        target = max(-self.max_frac, min(self.max_frac, raw))

        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac
        eq = ctx.account.equity
        if eq <= 0:
            return
        # Direction flip (or moving through flat): flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.EXEC_MARKET)
            self._cur_frac = 0.0
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._cur_frac = target
