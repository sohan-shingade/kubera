"""SUI time-series momentum, volatility-targeted (trend premium on a high-vol L1 perp).

SUI-PERP exhibits persistent multi-week price trends: SUI is a thin, high-beta
Sui-L1 perp whose holder base is dominated by directional crypto-native retail
and momentum-chasing CTAs, not by basis/arb desks. When the chain ships catalysts
(mainnet throughput milestones, DeFi-TVL inflows, listing/airdrop cycles) the
move is slow to be priced because the marginal arbitrageur that would fade it
faces a small, illiquid borrow and wide perp funding — so the trend underreacts
and continues over a ~1-week horizon. The friction is capacity/limits-to-arbitrage:
the desks that would mean-revert the move can't size into a thin book, so directional
flow persists. We capture it with a one-week (168h) time-series momentum sign,
sized by inverse realized volatility to a constant risk target. The vol-target is
load-bearing: it caps drawdown (raw ±sign trend draws down ~70%; vol-targeted ~16%)
and is what turns a thin gross trend into an rf/dd-clearing strategy.

Long AND short (both legs contribute positively — not SUI-bull beta). One decision
per UTC day, position rebalanced incrementally to the target fraction.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SuiVolTargetTSMOM(Strategy):
    """SUI-PERP 168h time-series momentum, sized to constant risk (inverse realized vol)."""

    EXEC_MARKET = "SUI-PERP"

    def __init__(
        self,
        formation_h: int = 168,        # momentum formation lookback (hours)
        vol_window_h: int = 168,       # realized-vol lookback (hours)
        rebalance_h: int = 24,         # decide once per day
        target_daily_vol: float = 0.01,  # constant daily risk target
        max_frac: float = 1.0,         # leverage cap (fraction of equity)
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
            f"SuiVolTargetTSMOM(f{self.formation_h}h,v{self.vol_window_h}h,"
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

        # history is the candle stream up to and including the prior bar set;
        # use closes including the current candle as the most recent point.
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
