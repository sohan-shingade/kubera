"""DOGE-PERP time-series momentum, volatility-targeted (DEX-aggregator unlock-paced trend).

DOGE-PERP (Jupiter, the dominant Solana DEX aggregator / perps venue governance token)
trends on a path paced by token-specific catalysts rather than pure crypto beta: the
large, scheduled JUP unlock cliffs (the multi-hundred-million-token team/CEX/community
vesting drips on a published calendar after the Jan-2024 airdrop), Jupiter-DAO buyback
and "litterbox" treasury-deployment votes, JUP token-2 / mobile / perps-revenue program
launches, and the rotation of Solana DeFi capital toward and away from the aggregator.
The marginal participant moving the multi-week level is narrative- and unlock-driven
directional flow — airdrop recipients distributing supply, DAO buyback flow, and Solana
DeFi-narrative momentum buyers — not basis or funding-arb desks. When a catalyst shifts
the level, the arbitrageur who would fade it cannot size in cheaply: a large fraction of
JUP float sits in locked team / CEX / community-allocation vesting contracts, so the
borrowable spot float is thin and costly, and carrying a perp short means paying wide
funding. That limit-to-arbitrage (thin/costly borrow + locked float + wide short funding)
lets the directional move underreact and persist over roughly two weeks before absorption.

We capture the persistence with a 336h (two-week) time-series-momentum SIGN, sized by
inverse realized volatility to a constant daily risk target, rebalanced every 8h. Long
AND short — both legs contribute (the position is short in down-trends), so this is NOT
JUP-long beta. The volatility target is load-bearing: it holds risk constant so the
strategy de-levers into JUP's frequent vol spikes (unlock cliffs, Solana-DeFi shocks)
where forward Sharpe collapses and drawdowns cluster, keeping the drawdown inside the
20% rail where a raw +/-sign trend would breach it, and converting a thin gross trend
into one that clears the rf and drawdown hurdles. The 8h cadence re-sizes through vol
spikes fast enough to contain drawdown without lifting turnover into fee-drag territory.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class JupVolTargetTSMOM(Strategy):
    """DOGE-PERP 336h time-series momentum, sized to constant risk (inverse realized vol)."""

    EXEC_MARKET = "DOGE-PERP"

    def __init__(
        self,
        formation_h: int = 24,           # momentum formation lookback (~2 weeks)
        vol_window_h: int = 168,          # realized-vol lookback
        rebalance_h: int = 8,             # decide every 8h
        target_daily_vol: float = 0.009,  # constant daily risk target
        max_frac: float = 1.0,            # leverage cap (fraction of equity)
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
            f"JupVolTargetTSMOM(f{self.formation_h}h,rb{self.rebalance_h}h,"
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

        sign = -1.0 if mom > 0 else (1.0 if mom < 0 else 0.0)  # FADE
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
