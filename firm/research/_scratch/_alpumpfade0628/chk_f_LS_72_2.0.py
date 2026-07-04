from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxOverreactionFade(Strategy):
    """Fade AVAX 48-72h price overextensions; exit on z-decay (hysteresis)."""

    def __init__(self, lookback: int = 72, entry_z: float = 2.0,
                 exit_z: float = 0.5, alloc: float = 0.5, short_only: bool = False):
        self.lookback = lookback
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.alloc = alloc
        self.short_only = short_only

    @property
    def name(self) -> str:
        m = "S" if self.short_only else "LS"
        return f"AvaxOverreactionFade({m},lb{self.lookback}h,z{self.entry_z})"

    def reset(self) -> None:
        pass

    def _cur_side(self, ctx, market):
        for p in ctx.positions:
            mkt = p.get("market") if isinstance(p, dict) else getattr(p, "market", None)
            if mkt != market:
                continue
            side = p.get("side") if isinstance(p, dict) else getattr(p, "side", None)
            return 1 if "long" in str(side).lower() else -1
        return 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        if len(history) < self.lookback + 1:
            return Signal.HOLD

        closes = [c.close for c in history[-self.lookback:]]
        n = len(closes)
        mean = sum(closes) / n
        var = sum((x - mean) ** 2 for x in closes) / n
        std = var ** 0.5
        if std <= 0:
            return Signal.HOLD
        z = (candle.close - mean) / std

        cur = self._cur_side(ctx, candle.market)

        if self.short_only:
            if z >= self.entry_z:
                target = -1
            elif z <= self.exit_z:
                target = 0
            else:
                target = cur
        else:
            if z >= self.entry_z:
                target = -1
            elif z <= -self.entry_z:
                target = 1
            elif abs(z) <= self.exit_z:
                target = 0
            else:
                target = cur

        if target == cur:
            return Signal.HOLD
        if cur != 0:
            ctx.close_position(candle.market)
        if target != 0:
            size = (ctx.account.cash * self.alloc) / candle.close
            if size > 0:
                ctx.market_order(candle.market, Side.LONG if target > 0 else Side.SHORT, size)
        return Signal.HOLD
