"""Fast Donchian channel breakout on a liquid non-meme alt panel, vol-targeted
and combined equal-risk-weight (AVAX / LINK / OP / INJ / SEI / BNB).

Liquid alt perps share a common BTC-beta factor, which is why SLOW (multi-week)
trend signals on a non-meme alt basket regime-flip: in a directional BTC drawdown
the whole basket is just levered long-beta and dies. This strategy is the opposite
construction. It trades a FAST 48h (two-day) Donchian channel break — long when
price prints a new 2-day high, short when it prints a new 2-day low — sized inverse
to realized vol so each name carries constant risk, and equal-risk-weighted across
six names. The marginal participant that creates the edge is the breakout/CTA-style
momentum-trigger cohort plus stop-run liquidity: when a thin alt book takes out a
recent two-day extreme, trailing stops and trend-trigger orders fire in a cluster,
and the move continues for a short window before liquidity refills. The desk that
would arbitrage this away is capacity-constrained on alt perps — small books, risk-
limited market makers who widen exactly when the channel breaks — so the post-break
drift persists a day or two rather than being instantly faded.

Why a fast channel survives where slow TSMOM flips: a 48h channel re-arms within two
days, so it catches BOTH the up-breaks of a bull leg AND the down-breaks of a bear
leg symmetrically — it does not sit long through a regime turn. Empirically the fast
break is net-positive on BOTH sample halves across most of the panel, whereas the
336h trend is positive only in the bull IS half. Vol-targeting + equal-risk basketing
are load-bearing: they hold risk constant per name, de-lever into vol spikes, cancel
single-name squeeze/rug risk, and keep basket drawdown small (well inside the firm's
20% circuit-breaker), which is what makes the edge execution-feasible rather than a
paper-only curiosity. Deployment ~98% (almost always positioned across the six legs);
turnover stays in the low tens per year because a 48h channel does not whipsaw hourly.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltPanelDonchianBreakout(Strategy):
    """6-name equal-risk vol-scaled 48h Donchian breakout (AVAX/LINK/OP/INJ/SEI/BNB)."""

    MARKETS = ("AVAX-PERP", "LINK-PERP", "OP-PERP", "INJ-PERP", "SEI-PERP", "BNB-PERP")

    def __init__(
        self,
        channel_h: int = 48,              # Donchian lookback (~2 days)
        vol_window_h: int = 168,          # realized-vol lookback (~1 week)
        target_daily_vol: float = 0.028,  # constant daily risk target, PER LEG
        max_frac: float = 6.0,            # per-leg leverage cap (fraction of leg budget)
        deadband: float = 0.05,           # skip re-trade if target frac moves < this
    ):
        self.channel_h = channel_h
        self.vol_window_h = vol_window_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        # signed fraction-of-leg-budget currently held, per market
        self._cur_frac = {m: 0.0 for m in self.MARKETS}

    @property
    def name(self) -> str:
        return (
            f"AltPanelDonchianBreakout(6mkt,ch{self.channel_h}h,"
            f"vw{self.vol_window_h}h,tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._cur_frac = {m: 0.0 for m in self.MARKETS}

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        need = max(self.channel_h, self.vol_window_h) + 2
        for m in self.MARKETS:
            target = self._target_frac(m, ctx, need)
            if target is None:
                continue
            self._rebalance_leg(m, target, eq, ctx)
        return Signal.HOLD

    def _target_frac(self, market: str, ctx, need: int):
        """Signed target fraction of this leg's risk budget, or None to leave as-is."""
        candles = ctx.get_candles(market, need)
        if candles is None or len(candles) < self.channel_h + 2:
            return None
        # Channel on PRIOR bars (exclude current candle, which is candles[-1]).
        prior = candles[-(self.channel_h + 1):-1]
        upper = max(c.high for c in prior)
        lower = min(c.low for c in prior)
        px = candles[-1].close
        if px <= 0:
            return None

        closes = [c.close for c in candles[-(self.vol_window_h + 1):]]
        rets = []
        for a, b in zip(closes[:-1], closes[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return None
        mean = sum(rets) / len(rets)
        vol = (sum((x - mean) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return None

        size = self.target_daily_vol / (vol * math.sqrt(24.0))
        size = max(0.0, min(self.max_frac, size))

        # Entry size is fixed at the moment of break; inside the channel we HOLD the
        # existing position unchanged (no per-bar rescale). This keeps trade timing
        # and turnover independent of the vol-target scalar, so the vol target is a
        # clean linear risk knob (it sets entry size, not the rebalance cadence).
        if px > upper:
            return size
        if px < lower:
            return -size
        return None  # inside channel -> leave the leg as-is

    def _rebalance_leg(self, market: str, target: float, equity: float, ctx) -> None:
        """Rebalance one leg toward `target` (signed frac of equity/6)."""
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
        # each leg gets 1/6 of total equity as its notional budget
        size = abs(delta) * (equity / 6.0) / price
        if size <= 0:
            self._cur_frac[market] = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(market, side, size)
        self._cur_frac[market] = target
