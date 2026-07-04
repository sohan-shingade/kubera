"""Alt funding-extreme FADE basket (LINK / AVAX / DOGE / SUI), vol-targeted.

Funding extremes on Hyperliquid alt perps mark crowded one-sided positioning. When a
name's funding goes very positive, the marginal participant is the leverage-chasing
retail / momentum-long cohort that must keep PAYING funding to shorts; the basis-arb
desk that would neutralize the imbalance is capacity-constrained PER NAME, because alt
spot borrow is lumpy and expensive and there is no cheap staking float to short against.
The crowd unwinds over the funding cycle and the perp reverts toward fair value, so the
trader who takes the carry-COLLECTING side (short the over-funded name) is paid to wait
for the reversion. This is the FADE of the extreme, not the follow.

We measure each name's 24h-smoothed funding rate, z-score it against its trailing 14-day
distribution, and when |z| > zt we hold the carry-collecting side: SHORT when z>0 (funding
high, longs over-pay), LONG when z<0 (funding deeply negative, shorts over-pay). Each leg
is sized inverse-realized-vol to a constant daily risk target and combined equal-risk-
weight (1/4 of the budget per name). Averaging four idiosyncratic names cancels single-
name squeezes and isolates the common over-positioning-reversion factor. Vol-targeting
de-levers into the alts' frequent vol spikes, keeping basket drawdown bounded. Below the
threshold a leg is flat; with four names and zt~1.0 something is usually on, so capital is
deployed a meaningful fraction of the time without being permanently long beta.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltFundingFadeBasket(Strategy):
    """LINK/AVAX/DOGE/SUI funding-extreme fade, equal-risk-weight, vol-targeted."""

    MARKETS = ("LINK-PERP", "AVAX-PERP", "DOGE-PERP", "SUI-PERP")

    def __init__(
        self,
        z_window_h: int = 336,            # trailing window for the funding z-score (~14d)
        fund_smooth_h: int = 24,          # smooth funding over 24h before z-scoring
        z_threshold: float = 0.0,         # |z| gate to be in the trade
        vol_window_h: int = 336,          # realized-vol lookback for sizing
        rebalance_h: int = 8,             # decide every rb hours (also the min-hold clock)
        target_daily_vol: float = 0.006,  # constant daily risk target, PER LEG
        max_frac: float = 1.0,            # per-leg leverage cap (fraction of leg budget)
        deadband: float = 0.05,           # skip re-trade if target frac moves < this
    ):
        self.z_window_h = z_window_h
        self.fund_smooth_h = fund_smooth_h
        self.z_threshold = z_threshold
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
            f"AltFundingFadeBasket(LINK+AVAX+DOGE+SUI,zw{self.z_window_h}h,"
            f"zt{self.z_threshold:.1f},rb{self.rebalance_h}h)"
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

        for m in self.MARKETS:
            target = self._target_frac(m, ctx)
            if target is None:
                continue
            self._rebalance_leg(m, target, eq, ctx)
        return Signal.HOLD

    def _funding_z(self, market: str, ctx):
        """z-score of the latest 24h-smoothed funding vs its trailing distribution."""
        need = self.z_window_h + self.fund_smooth_h + 2
        rates = ctx.get_funding_rates(market, need)
        if rates is None or len(rates) < self.z_window_h + self.fund_smooth_h + 1:
            return None
        f = [r for (_ts, r) in rates]
        w = self.fund_smooth_h
        # rolling mean of funding over the last `w` hours, one value per hour
        smoothed = []
        for k in range(w, len(f) + 1):
            window = f[k - w:k]
            smoothed.append(sum(window) / w)
        if len(smoothed) < self.z_window_h + 1:
            return None
        sample = smoothed[-(self.z_window_h + 1):-1]   # trailing distribution (exclude current)
        cur = smoothed[-1]
        mean = sum(sample) / len(sample)
        var = sum((x - mean) ** 2 for x in sample) / len(sample)
        sd = math.sqrt(var)
        if sd <= 0:
            return None
        return (cur - mean) / sd

    def _target_frac(self, market: str, ctx):
        """Signed target fraction of this leg's budget, or None to leave as-is."""
        z = self._funding_z(market, ctx)
        if z is None:
            return None
        if abs(z) < self.z_threshold:
            return 0.0   # below the gate -> flat this leg

        # FADE: collect carry on the crowded side. z>0 (funding high) -> SHORT.
        side = -1.0 if z > 0 else 1.0

        candles = ctx.get_candles(market, self.vol_window_h + 2)
        if candles is None or len(candles) < self.vol_window_h + 1:
            return None
        closes = [c.close for c in candles]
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

        raw = side * self.target_daily_vol / (vol * math.sqrt(24.0))
        return max(-self.max_frac, min(self.max_frac, raw))

    def _rebalance_leg(self, market: str, target: float, equity: float, ctx) -> None:
        candles = ctx.get_candles(market, 2)
        if not candles:
            return
        price = candles[-1].close
        if price <= 0:
            return
        cur = self._cur_frac[market]
        if abs(target - cur) < self.deadband:
            return
        # Direction flip or move to flat: flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(market)
            cur = 0.0
            if target == 0.0:
                self._cur_frac[market] = 0.0
                return
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur_frac[market] = target
            return
        size = abs(delta) * (equity / len(self.MARKETS)) / price
        if size <= 0:
            self._cur_frac[market] = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(market, side, size)
        self._cur_frac[market] = target
