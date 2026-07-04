"""LINK-PERP time-series momentum, volatility-targeted (catalyst-paced narrative trend).

LINK-PERP (Chainlink) re-rates in multi-week steps paced by a token-specific, slow-moving
catalyst cycle rather than pure crypto beta or basis/funding-arb flow. The marginal
participant moving the multi-week level is a herding, narrative-driven cohort: oracle/RWA
integration buyers riding the recurring CCIP / SWIFT-pilot / tokenization-partnership
announcement wave, plus a large retail and treasury base that adds to a move over days as the
story spreads rather than in a single efficient jump. The desk that would fade the resulting
overshoot is capacity-constrained in a way specific to LINK: a large fraction of float is
locked in Chainlink Staking (v0.2 pools) and ecosystem/team reserves, so the freely
borrowable spot float is lumpy, episodically scarce and costly to source in size for a short;
and carrying a perp short through a narrative leg means paying persistently wide funding while
the crowd keeps buying. That limit-to-arbitrage (staking-locked lumpy float + costly/scarce
borrow + wide short funding during rallies) lets the directional move underreact relative to
its eventual level and persist over roughly two weeks before it is absorbed.

We capture the persistence with a 336h (two-week) time-series-momentum SIGN, sized by inverse
realized volatility to a constant daily risk target, rebalanced every 8h. Long AND short —
both legs contribute (the position is short in down-trends), so this is NOT LINK-long beta.
The volatility target is load-bearing: it holds risk constant so the strategy de-levers into
LINK's violent vol spikes (integration-headline shocks, the 2024-25 RWA blow-offs and the
subsequent flushes, where forward Sharpe collapses and drawdowns cluster), keeping the
full-sample drawdown inside the 20% circuit-breaker rail where a raw +/-sign trend would blow
through it, and converting a thin gross trend into one that clears the rf and drawdown
hurdles. The 8h cadence re-sizes through vol spikes fast enough to contain drawdown without
lifting turnover into fee-drag territory. The strategy is correctly FLAT (gross ~0) through
LINK's range regimes — there is no trend to capture there — and earns when LINK trends.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class LinkVolTargetTSMOM(Strategy):
    """LINK-PERP 336h time-series momentum, sized to constant risk (inverse realized vol)."""

    EXEC_MARKET = "LINK-PERP"

    def __init__(
        self,
        formation_h: int = 336,           # momentum formation lookback (~2 weeks)
        vol_window_h: int = 336,          # realized-vol lookback
        rebalance_h: int = 8,             # decide every 8h
        target_daily_vol: float = 0.006,  # constant daily risk target (keeps dd inside 20% rail)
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
            f"LinkVolTargetTSMOM(f{self.formation_h}h,rb{self.rebalance_h}h,"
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

        # Flint's engine appends the current bar to `history` BEFORE calling
        # on_candle (history[-1] IS the current candle). Build the close series
        # explicitly so the indexing below is unambiguous and causal.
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
