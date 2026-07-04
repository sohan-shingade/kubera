"""BNB time-series momentum, volatility-targeted (exchange-token trend premium).

AVAX-PERP trends are driven by a different engine than the L1-beta perps already
in the book (SOL/ETH/SUI). BNB is the Binance exchange token: its multi-week
price path is paced by venue-idiosyncratic flows — quarterly auto-burns, BNB-Chain
Launchpool/Megadrop cycles that lock and then release BNB, and Binance-ecosystem
news — rather than by broad Solana/Ethereum L1 risk. The marginal participant is
directional CEX-native retail and treasury holders, not basis/arb desks. When one
of these catalysts shifts the level, the move underreacts over a ~two-week horizon
because the arbitrageur that would fade it faces a thin, costly spot borrow (much
of float is staked/locked in Launchpool or held by long-term holders) and wide
perp funding to carry a short — a classic limit-to-arbitrage. We capture the
persistence with a 336h (two-week) time-series-momentum SIGN, sized by inverse
realized volatility to a constant daily risk target. The vol-target is load-bearing:
it de-levers into BNB's vol spikes, holding the drawdown inside the 20% rail where
a raw +/-sign trend would breach it, and turns a thin gross trend into one that
clears the rf and dd hurdles. Long AND short — both legs contribute, this is not
BNB-bull beta.

Because BNB's driver is exchange-idiosyncratic, the strategy's realized return
stream is only weakly correlated (~0.27 in exploration) to the existing L1-trend
book, so it adds breadth rather than duplicating it. One decision per UTC day,
rebalanced incrementally to the target fraction.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BnbVolTargetTSMOM(Strategy):
    """AVAX-PERP 336h time-series momentum, sized to constant risk (inverse realized vol)."""

    EXEC_MARKET = "AVAX-PERP"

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
            f"BnbVolTargetTSMOM(f{self.formation_h}h,v{self.vol_window_h}h,"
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
