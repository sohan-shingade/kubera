"""AVAX volatility-targeted Donchian breakout (Avalanche L1 channel trend).

AVAX-PERP (Avalanche, an L1 smart-contract chain) trends on a path paced by
L1-specific directional catalysts rather than purely broad crypto beta: subnet /
Avalanche9000 launches and mainnet upgrades, validator-set and staking-economics
changes, the scheduled AVAX token-unlock vesting cliffs (foundation/team/investor
supply that drips on a published calendar), and capital rotation across competing
L1s (SOL / AVAX / SUI / NEAR). The marginal participant moving the multi-week level
is narrative-driven and governance-driven directional flow — L1 allocators, staking
desks, ecosystem-incentive farmers — not basis or funding-arb desks. When one of
these catalysts shifts the level, the arbitrageur who would fade it cannot size in
cheaply: a large fraction of AVAX float is staked or locked in vesting contracts, so
the borrowable spot float is thin and the borrow is costly, and carrying a perp short
means paying wide funding. That limit-to-arbitrage (staked+locked float + thin/costly
borrow + wide short funding) lets the directional move underreact and persist over
roughly one-to-two weeks before it is absorbed.

We capture the persistence with a stop-and-reverse Donchian channel: go long when the
close breaks above the trailing N-hour high, flip short when it breaks below the
trailing N-hour low, and stay deployed in that direction until the opposite channel
breaks. This is a PRICE-CHANNEL state machine (path-dependent entry/exit levels), not
a fixed-lookback return-sign TSMOM — a deliberately different mechanism from the trend
pool. Position size is inverse-realized-volatility scaled to a constant daily risk
target, re-sized every 8h: the vol target is load-bearing, holding risk constant so
the strategy de-levers into AVAX's frequent vol spikes (around unlock cliffs and L1
rotation shocks where forward Sharpe collapses and drawdowns cluster), keeping the
drawdown inside the 20% rail where a raw breakout would breach it. Stop-and-reverse
keeps the book continuously deployed (~99%) at low turnover (no fee-drag), long AND
short — both legs contribute, so this is NOT AVAX-long beta.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxVolTargetDonchian(Strategy):
    """AVAX-PERP stop-and-reverse Donchian breakout, sized to constant risk."""

    EXEC_MARKET = "AVAX-PERP"

    def __init__(
        self,
        channel_h: int = 240,             # Donchian channel lookback (~10 days)
        vol_window_h: int = 336,          # realized-vol lookback (~2 weeks)
        rebalance_h: int = 8,             # re-size to vol target every 8h
        target_daily_vol: float = 0.009,  # constant daily risk target
        max_frac: float = 1.0,            # leverage cap (fraction of equity)
    ):
        self.channel_h = channel_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._dir: float = 0.0      # current trend direction: +1 long, -1 short, 0 flat
        self._cur_frac: float = 0.0
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"AvaxVolTargetDonchian(c{self.channel_h}h,rb{self.rebalance_h}h,"
            f"tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._dir = 0.0
        self._cur_frac = 0.0
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1

        need = max(self.channel_h, self.vol_window_h) + 1
        if len(history) < need:
            return Signal.HOLD

        # Donchian channel from the PRIOR channel_h closes (exclude current candle so
        # the break is causal — current close is compared against the past channel).
        prior = [c.close for c in history[-self.channel_h:]]
        ch_high = max(prior)
        ch_low = min(prior)
        px = candle.close

        # Update trend direction on a channel break (stop-and-reverse).
        if px >= ch_high:
            self._dir = 1.0
        elif px <= ch_low:
            self._dir = -1.0
        # else: hold prior direction.

        # Only act on the rebalance cadence (re-size to vol target).
        if i % self.rebalance_h != 0:
            return Signal.HOLD
        if self._dir == 0.0:
            return Signal.HOLD

        # realized vol of last vol_window_h hourly log returns (causal)
        closes = [c.close for c in history[-(self.vol_window_h + 1):]] + [px]
        rets = []
        for a, b in zip(closes[:-1], closes[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD

        raw = self._dir * self.target_daily_vol / (vol * math.sqrt(24.0))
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
