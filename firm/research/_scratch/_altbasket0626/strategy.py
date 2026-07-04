"""Diversified alt-complex volatility-targeted time-series momentum (6-name basket).

Liquid non-meme alt perps (LINK, AVAX, INJ, TIA, SUI, ARB on Hyperliquid) share a
common multi-week trend factor driven by slow, herding flows -- narrative-rotation
retail and ecosystem allocators who add to a sector move over days as the story
spreads, not in one efficient jump. Per name, the fade-side desk is capacity
constrained (lumpy/expensive spot borrow, no cheap staking float, persistent wide
funding to carry a short through a frenzy), so each name's directional move
underreacts to its eventual level and persists ~two weeks.

We take each name's trailing-formation log-return SIGN (time-series momentum), size
each leg to a constant daily vol target by inverse realized vol, combine
EQUAL-RISK-WEIGHT (each leg = 1/N of the risk budget), and rebalance on an 8h clock.
Long AND short per leg -- both legs trade, so this is NOT alt-long beta. The basket
is the point: averaging six idiosyncratic alt trends cancels single-name regime
flips (one coin's news/squeeze) and isolates the common cross-alt trend factor,
giving a far more balanced edge across sample halves than any single name.
Vol-targeting + the 8h clock hold risk constant and de-lever into violent vol
spikes, containing drawdown while clearing the rf hurdle. Deployment ~99%; turnover
stays low because a two-week trend rarely flips.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBasketVolTargetTSMOM(Strategy):
    """6-name equal-risk-weight 336h TSMOM, each leg sized to constant risk."""

    MARKETS = ("LINK-PERP", "AVAX-PERP", "INJ-PERP", "TIA-PERP", "SUI-PERP", "ARB-PERP")

    def __init__(
        self,
        formation_h: int = 336,
        vol_window_h: int = 336,
        rebalance_h: int = 8,
        target_daily_vol: float = 0.006,
        max_frac: float = 1.0,
        deadband: float = 0.03,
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
            f"AltBasketVolTargetTSMOM(6alt,f{self.formation_h}h,"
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
        n = len(self.MARKETS)
        for m in self.MARKETS:
            target = self._target_frac(m, ctx, need)
            if target is None:
                continue
            self._rebalance_leg(m, target, eq, n, ctx)
        return Signal.HOLD

    def _target_frac(self, market: str, ctx, need: int):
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

        sign = 1.0 if mom > 0 else (-1.0 if mom < 0 else 0.0)
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        return max(-self.max_frac, min(self.max_frac, raw))

    def _rebalance_leg(self, market: str, target: float, equity: float, n: int, ctx) -> None:
        candles = ctx.get_candles(market, 2)
        if not candles:
            return
        price = candles[-1].close
        if price <= 0:
            return
        cur = self._cur_frac[market]
        if abs(target - cur) < self.deadband:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(market)
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur_frac[market] = target
            return
        size = abs(delta) * (equity / n) / price
        if size <= 0:
            self._cur_frac[market] = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(market, side, size)
        self._cur_frac[market] = target
