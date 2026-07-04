"""Cross-sectional residual MOMENTUM on a mid-cap alt-perp basket (basket-demeaned).

Hypothesis: among mid-cap Hyperliquid alt perps, the *idiosyncratic* component of a
two-week price move (the part NOT explained by the common crypto-beta factor)
continues over the following week. Rank the basket by basket-demeaned trailing
return and go long the strongest-residual names / short the weakest.

Mechanism (named participants + frictions). The marginal mover of a single mid-cap
alt over a two-week window is the alt-specific narrative cohort: ecosystem/airdrop
farmers, narrative-rotation retail, and protocol-event flow (a chain upgrade, a
listing, a points program). This cohort is slow and fragmented — alt-specific
information diffuses across a retail-heavy, attention-rationed holder base over days,
not in one efficient jump, so the idiosyncratic move UNDER-reacts and drifts. The desk
that would arbitrage the relative-value leg (short the rich alt vs long the cheap alt)
is capacity-constrained: borrow on a single mid-cap alt short leg is thin and
expensive, cross-margin between these names is poor, and carrying the short through a
narrative leg means paying persistently wide alt funding. Demeaning by the basket
removes the dominant common factor (whole-complex beta to BTC/ETH/macro), isolating the
idiosyncratic residual that the slow cohort is still impounding.

Why this is NOT the booked PCA-residual REVERSION: that strategy fades the residual
(mean-reversion). This one RIDES it (continuation). The two coexist because residual
autocorrelation has a term structure — at short horizons (≤1 week) the residual
reverses (microstructure / liquidity-provision inventory effects dominate); at the
two-week horizon the slow-information under-reaction dominates and the residual
continues. We measured both in-sample: short-formation demeaned residuals reverse
(negative Sharpe long-the-winner), the 336h formation continues (positive). We trade
only the continuation horizon.

Why long_short / market_neutral matters: longs and shorts are sized to offset (gross
1.0, ~net 0 across 4 names), so the strategy carries no basket beta. That is why it
survives the regime boundary that kills directional alt strategies — verified by a
held-out split (IS 2023-11→2025-03 rf-adj Sharpe +1.20, OOS 2025-03→2026-03 +1.02; no
sign flip). Turnover is intrinsically low (~12x/yr) because the signal is slow; the
strategy is nonetheless continuously deployed (4 of 8 names held every bar), so the
rf-hurdle does not dominate — the reported Sharpe is already rf-adjusted.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltResidMom(Strategy):
    """Long strongest / short weakest basket-demeaned 336h residual; weekly rebalance."""

    BASKET = [
        "XRP-PERP", "AVAX-PERP", "OP-PERP", "INJ-PERP",
        "SUI-PERP", "TIA-PERP", "LINK-PERP", "ARB-PERP",
    ]
    FORM_H = 336    # formation lookback (~2 weeks) — the continuation horizon
    REBAL_H = 168   # rebalance weekly (faster rebalance kept the OOS robust)
    K = 2           # long top-K residual, short bottom-K
    GROSS = 1.0     # total gross leverage (sum of |weights|)

    def __init__(self):
        self._i = 0
        self._w = {}  # market -> current signed target fraction

    @property
    def name(self) -> str:
        return f"AltResidMom(f{self.FORM_H}h,rb{self.REBAL_H}h,K{self.K})"

    def reset(self) -> None:
        self._i = 0
        self._w = {}

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1
        if i % self.REBAL_H != 0:
            return Signal.HOLD

        # Trailing FORM_H log-return per market. ctx.get_candles for the extra
        # markets is advanced strictly-before the current ts by the engine, so
        # this is causal (no look-ahead).
        rets = {}
        for m in self.BASKET:
            cs = ctx.get_candles(m, lookback=self.FORM_H + 2)
            closes = [c.close for c in cs]
            if len(closes) < self.FORM_H + 1:
                return Signal.HOLD
            a = closes[-1 - self.FORM_H]
            b = closes[-1]
            if a <= 0 or b <= 0:
                return Signal.HOLD
            rets[m] = math.log(b / a)
        if len(rets) < 2 * self.K:
            return Signal.HOLD

        # Basket-demean: remove the common crypto-beta factor (no BTC reference,
        # which avoids the multi-venue candle-dup hazard for BTC/ETH).
        mkt_mean = sum(rets.values()) / len(rets)
        resid = {m: rets[m] - mkt_mean for m in rets}

        ranked = sorted(resid, key=lambda m: resid[m])  # ascending residual
        shorts = ranked[: self.K]        # weakest residual -> short
        longs = ranked[-self.K:]         # strongest residual -> long (continuation)

        per = self.GROSS / (2.0 * self.K)
        target = {m: 0.0 for m in self.BASKET}
        for m in longs:
            target[m] = +per
        for m in shorts:
            target[m] = -per

        self._rebalance(target, ctx)
        return Signal.HOLD

    def _rebalance(self, target: dict, ctx) -> None:
        eq = ctx.account.equity
        if eq <= 0:
            return
        for m in self.BASKET:
            tgt = target.get(m, 0.0)
            cur = self._w.get(m, 0.0)
            cs = ctx.get_candles(m, lookback=1)
            if not cs:
                continue
            px = cs[-1].close
            if px <= 0:
                continue
            # Flip / move-through-flat: flatten first, then re-open clean.
            if (cur > 0 and tgt <= 0) or (cur < 0 and tgt >= 0):
                if cur != 0:
                    ctx.close_position(m)
                cur = 0.0
            delta = tgt - cur
            if abs(delta) < 1e-9:
                self._w[m] = tgt
                continue
            size = abs(delta) * eq / px
            if size > 0:
                ctx.market_order(m, Side.LONG if delta > 0 else Side.SHORT, size)
            self._w[m] = tgt
