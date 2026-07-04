"""SEI time-series momentum, volatility-targeted (incentive-emission trend premium).

SEI-PERP multi-week price paths are paced by a token-supply engine distinct from
the L1-beta perps already in the trend book (SOL/ETH/SUI) and from the exchange-token
trend already booked on BNB. SEI is a young, high-emission L1: its float is dominated
by vesting team/investor allocations and by airdrop/points-program farmers, and its
level is repriced by scheduled unlock cliffs and incentive-program narrative shifts
("points season", ecosystem grants, foundation liquidity programs). The marginal
participant setting the multi-week direction is directional, retail-and-farmer flow,
not delta-neutral basis desks. When one of these supply/narrative catalysts moves the
level, the move underreacts over a ~two-week horizon because the arbitrageur that would
fade it faces a thin and costly spot borrow (most circulating SEI is staked for
emissions or held by farmers waiting for the next unlock) and must pay wide perp
funding to carry the short — a textbook limit-to-arbitrage. We harvest the persistence
with a 336h (two-week) time-series-momentum SIGN, sized by inverse realized volatility
to a constant daily risk target. The vol-target is load-bearing: SEI's vol regime
shifts violently around unlocks, and inverse-vol sizing de-levers into those spikes so
the drawdown stays inside the risk rail where a raw +/-1 sign trend would breach it.
Long AND short — both legs contribute in exploration (early and late halves both
positive), so this is alpha, not SEI-bull beta. Because the driver is SEI-idiosyncratic
supply mechanics, the return stream adds breadth to the existing L1/exchange trend book
rather than duplicating it. One decision per UTC day, rebalanced incrementally.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SeiVolTargetTSMOM(Strategy):
    """SEI-PERP 336h time-series momentum, sized to constant risk (inverse realized vol)."""

    EXEC_MARKET = "SEI-PERP"

    def __init__(
        self,
        formation_h: int = 336,          # momentum formation lookback (hours, ~2 weeks)
        vol_window_h: int = 336,         # realized-vol lookback (hours)
        rebalance_h: int = 24,           # decide once per UTC day
        target_daily_vol: float = 0.007,  # constant daily risk target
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
            f"SeiVolTargetTSMOM(f{self.formation_h}h,v{self.vol_window_h}h,"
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
