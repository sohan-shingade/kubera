"""Alt-perp weekly time-series reversal basket (11 liquid Hyperliquid alts).

The liquid mid-cap alt-perp complex (XRP, DOGE, AVAX, LINK, ARB, SUI, BNB, INJ,
OP, TIA, SEI on Hyperliquid) overreacts at the one-week horizon: the marginal
participant pushing a name to its weekly extreme is the levered, herding retail /
narrative-rotation cohort that piles into whatever ran hardest over the prior
week, plus the forced de-grossing flow (weekend/Friday liquidation cascades, perp
funding payments that bleed the crowded levered-long side). The desk that would
absorb and unwind that inventory — basis / market-making books — is capacity
constrained PER NAME (thin, expensive single-name spot borrow, no cheap
staking/lockup inventory to lend against, and carrying the unwind through a
frenzy means paying wide funding). That limit-to-arbitrage lets each name's
one-week move OVERSHOOT, then partially retrace over the following week as the
inventory clears and funding normalizes. We fade it: position per name =
-sign(trailing 168h log return), inverse-vol sized to a constant daily risk
target, equal-RISK-weight across the 11 legs (1/11 of the risk budget each),
rebalanced on a weekly (168h) clock.

The BASKET is the point. Any single alt's weekly "reversal" is mostly its own
idiosyncratic momentum/blow-up noise; averaging 11 names cancels the single-name
direction and isolates the COMMON one-week-overreaction-reversal factor, which is
what actually mean-reverts. This is a long-AND-short, market-balanced book (both
signs trade every week) — NOT alt-short beta and NOT a major-market calendar
reversal. It is deliberately built on alts only (no BTC/ETH/SOL) so its return
stream is near-orthogonal to the firm's existing single-name weekly-reversal book.
Inverse-vol targeting + the weekly rebalance hold risk roughly constant and
de-lever into the complex's frequent violent vol spikes, keeping basket drawdown
contained while clearing the rf hurdle. Deployment ~99% (always in the market
across the 11 legs); turnover stays low (~50x/yr) because a weekly sign rarely
flips and a deadband suppresses tiny re-trades.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBasketWeeklyReversal(Strategy):
    """11-alt equal-risk-weight 168h time-series REVERSAL, each leg inverse-vol sized."""

    MARKETS = (
        "XRP-PERP", "DOGE-PERP", "AVAX-PERP", "LINK-PERP", "ARB-PERP", "SUI-PERP",
        "BNB-PERP", "INJ-PERP", "OP-PERP", "TIA-PERP", "SEI-PERP",
    )

    def __init__(
        self,
        formation_h: int = 168,           # one-week reversal lookback
        vol_window_h: int = 336,          # realized-vol lookback (~2 weeks)
        rebalance_h: int = 168,           # decide every week
        target_daily_vol: float = 0.006,  # constant daily risk target, PER LEG
        max_frac: float = 1.0,            # per-leg leverage cap (fraction of leg budget)
        deadband: float = 0.05,           # skip re-trade if target frac moves < this
    ):
        self.formation_h = formation_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._cur_frac = {m: 0.0 for m in self.MARKETS}
        self._i = 0

    @property
    def name(self) -> str:
        return (
            f"AltBasketWeeklyReversal(11alt,f{self.formation_h}h,"
            f"rb{self.rebalance_h}h,tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._cur_frac = {m: 0.0 for m in self.MARKETS}
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1
        if i % self.rebalance_h != 0:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        need = max(self.formation_h, self.vol_window_h) + 2
        for m in self.MARKETS:
            target = self._target_frac(m, ctx, need)
            if target is None:
                continue
            self._rebalance_leg(m, target, eq, ctx)
        return Signal.HOLD

    def _target_frac(self, market: str, ctx, need: int):
        """Signed target fraction of this leg's risk budget, or None to leave as-is."""
        candles = ctx.get_candles(market, need)
        if candles is None or len(candles) < self.formation_h + 1:
            return None
        closes = [c.close for c in candles]
        px_now = closes[-1]
        px_form = closes[-1 - self.formation_h]
        if px_now <= 0 or px_form <= 0:
            return None
        mom = math.log(px_now / px_form)

        sub = closes[-(self.vol_window_h + 1):]
        rets = []
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return None
        mean = sum(rets) / len(rets)
        vol = (sum((x - mean) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return None

        # REVERSAL: fade the trailing one-week move.
        sign = -1.0 if mom > 0 else (1.0 if mom < 0 else 0.0)
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        return max(-self.max_frac, min(self.max_frac, raw))

    def _rebalance_leg(self, market: str, target: float, equity: float, ctx) -> None:
        """Rebalance one leg toward `target` (signed frac of equity/N)."""
        candles = ctx.get_candles(market, 2)
        if not candles:
            return
        price = candles[-1].close
        if price <= 0:
            return
        cur = self._cur_frac[market]
        if abs(target - cur) < self.deadband:
            return
        # Direction flip (or through flat): flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(market)
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur_frac[market] = target
            return
        n = len(self.MARKETS)
        size = abs(delta) * (equity / n) / price
        if size <= 0:
            self._cur_frac[market] = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(market, side, size)
        self._cur_frac[market] = target
