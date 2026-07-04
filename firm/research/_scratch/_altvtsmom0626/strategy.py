"""Single-name volatility-targeted time-series momentum on a Solana-ecosystem alt.

A liquid Solana-ecosystem alt-perp (PYTH / JUP on Hyperliquid) is pushed at the
1-2 week horizon by slow, herding flows: token-unlock recipients de-risking on a
known schedule, narrative-rotation retail, and ecosystem allocators who add to a
move over days as the story spreads rather than in one efficient jump. The desk
that would fade the overshoot is capacity-constrained per name -- borrowable spot
float is lumpy and dominated by a few large holders (expensive, scarce borrow),
there is no cheap staking float to lend against, and carrying a perp short through
a frenzy means paying persistently wide funding while the crowd keeps buying. That
limit-to-arbitrage lets the directional move underreact to the eventual level and
persist ~two weeks.

We take the sign of trailing-formation log-return (time-series momentum), size the
position to a constant daily vol target by inverse realized vol, and rebalance on
an 8h clock. Long AND short -- both legs trade, so this is NOT alt-long beta.
Vol-targeting + the 8h clock are load-bearing: they hold risk constant and de-lever
into the frequent violent vol spikes (blow-off tops / flushes), keeping drawdown
contained while clearing the rf hurdle. Deployment ~99%; turnover stays low because
a two-week trend rarely flips.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltVolTargetTSMOM(Strategy):
    """Single-name inverse-vol-sized TSMOM (sign of formation-horizon return)."""

    def __init__(
        self,
        market: str = "PYTH-PERP",
        formation_h: int = 336,
        vol_window_h: int = 336,
        rebalance_h: int = 8,
        target_daily_vol: float = 0.006,
        max_frac: float = 1.0,
        deadband: float = 0.03,
    ):
        self.market = market
        self.formation_h = formation_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._cur_frac = 0.0
        self._i = 0

    @property
    def name(self) -> str:
        tag = self.market.split("-")[0]
        return (
            f"AltVolTargetTSMOM({tag},f{self.formation_h}h,"
            f"rb{self.rebalance_h}h,tv{self.target_daily_vol:.3f})"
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
        if i % self.rebalance_h != 0:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        target = self._target_frac(history)
        if target is None:
            return Signal.HOLD
        self._rebalance(target, eq, history, ctx)
        return Signal.HOLD

    def _target_frac(self, history):
        # history[-1] is the current candle; use the full primary stream.
        if history is None or len(history) < self.formation_h + 1:
            return None
        closes = [c.close for c in history]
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

    def _rebalance(self, target: float, equity: float, history, ctx) -> None:
        price = history[-1].close
        if price <= 0:
            return
        cur = self._cur_frac
        if abs(target - cur) < self.deadband:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.market)
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-9:
            self._cur_frac = target
            return
        size = abs(delta) * equity / price
        if size <= 0:
            self._cur_frac = target
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.market, side, size)
        self._cur_frac = target
