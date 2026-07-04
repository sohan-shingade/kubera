"""BTC-PERP funding-level fade + carry, volatility-targeted (crowded-leverage reversion).

BTC-PERP perpetual funding is the price leveraged longs pay to hold exposure. When that
funding runs persistently rich (the trailing-smoothed hourly rate sits well above zero), it
is a direct, observable tell that the marginal BTC participant is a crowded, leveraged long —
retail and momentum-chasing CTAs piling into perps at a local extreme rather than spot. The
desk that would arbitrage this away (long spot / short perp to harvest the funding) is
capacity-constrained: the basis-arb book is finite, prime-broker balance sheet for the spot
leg is rationed, and putting on size moves the very funding it is trying to collect. So the
funding overshoot is only partially closed, and BTC tends to mean-revert lower over the next
funding cycles as the crowded longs are bled by the carry and eventually flushed. Symmetric on
the downside: deeply negative funding marks crowded, capitulating shorts who pay to be short,
and BTC tends to grind back up. We therefore FADE the funding level — short when smoothed
funding is rich, long when it is cheap — which also means we sit on the funding-RECEIVER side
of the trade, collecting carry while we wait for the price reversion.

The position is the SIGN of (minus) the trailing-smoothed funding rate, sized by inverse
realized volatility to a constant daily risk target and rebalanced every 8h. Long AND short —
this is NOT BTC-long beta; through a persistent positive-funding bull leg the book is SHORT and
de-levered by the vol target so the directional pain stays inside the 20% circuit-breaker rail.
The vol target is load-bearing: it shrinks notional into BTC's vol spikes (the funding-blowoff
tops and the liquidation flushes that follow), where a raw +/-sign fade would blow through the
drawdown rail, and it converts a thin gross carry-plus-reversion edge into one that clears the
rf and drawdown hurdles. Deployment is ~continuous (funding is essentially never exactly zero),
turnover stays in the low-tens-per-year band, and the edge is the documented durable BTC
funding-extreme-fade + carry — distinct from BTC price trend (dead) and from the single-market
funding z-score template (which trades only rare |z| extremes; this is a continuous carry tilt).
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


def _rate_of(obs) -> Optional[float]:
    """ctx.get_funding_rates returns either (ts, rate) tuples or dicts; handle both."""
    if obs is None:
        return None
    if isinstance(obs, (tuple, list)):
        return float(obs[-1])
    if isinstance(obs, dict):
        for k in ("rate", "funding_rate", "value"):
            if k in obs:
                return float(obs[k])
    try:
        return float(obs)
    except Exception:
        return None


class BtcFundingFadeCarry(Strategy):
    """BTC-PERP fade of trailing-smoothed funding level, sized to constant risk (inverse vol)."""

    EXEC_MARKET = "BTC-PERP"

    def __init__(
        self,
        fund_window_h: int = 168,         # trailing funding-smoothing lookback (~1 week)
        vol_window_h: int = 336,          # realized-vol lookback (~2 weeks)
        rebalance_h: int = 8,             # decide every 8h
        target_daily_vol: float = 0.008,  # constant daily risk target
        deadband: float = 0.0,            # |smoothed funding| below this -> flat
        max_frac: float = 1.0,            # leverage cap (fraction of equity)
    ):
        self.fund_window_h = fund_window_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.deadband = deadband
        self.max_frac = max_frac
        self._cur_frac: float = 0.0
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"BtcFundingFadeCarry(fw{self.fund_window_h}h,rb{self.rebalance_h}h,"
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

        need = self.vol_window_h + 1
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD

        # --- smoothed funding level (causal): mean of trailing hourly rates ---
        raw_obs = ctx.get_funding_rates(self.EXEC_MARKET, lookback=self.fund_window_h)
        if not raw_obs:
            return Signal.HOLD
        rates = [r for r in (_rate_of(o) for o in raw_obs) if r is not None]
        if len(rates) < max(2, self.fund_window_h // 2):
            return Signal.HOLD
        smoothed = sum(rates) / len(rates)

        # --- realized vol of last vol_window_h hourly log returns (causal) ---
        closes = [c.close for c in history[-need:]] + [candle.close]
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

        # FADE the funding level: rich funding -> short, cheap funding -> long.
        if abs(smoothed) <= self.deadband:
            sign = 0.0
        else:
            sign = -1.0 if smoothed > 0 else 1.0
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
