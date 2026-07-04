from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltXsRsiReversion(Strategy):
    """Cross-sectional, dollar-neutral RSI reversion across a basket of alt
    perps. Every `rebalance_h` hours: rank the basket by trailing Wilder RSI,
    go LONG the k most-oversold and SHORT the k most-overbought at equal
    notional (gross = equity, net ~0). Fades single-name overreaction relative
    to the basket; market beta and funding net across the long/short legs, so
    the edge is regime-neutral by construction (unlike single-name reversion,
    which flips when the tape turns trending).
    """

    def __init__(self, period: int = 14, k: int = 2, rebalance_h: int = 6):
        self.period = period
        self.k = k
        self.rebalance_h = rebalance_h

    @property
    def name(self) -> str:
        return f"AltXsRsiReversion(p{self.period},k{self.k},rb{self.rebalance_h}h)"

    def reset(self) -> None:
        pass

    def _rsi(self, closes: List[float]) -> Optional[float]:
        n = self.period
        if len(closes) < n + 1:
            return None
        gains = losses = 0.0
        for i in range(1, n + 1):
            d = closes[i] - closes[i - 1]
            if d >= 0:
                gains += d
            else:
                losses -= d
        avg_gain = gains / n
        avg_loss = losses / n
        for i in range(n + 1, len(closes)):
            d = closes[i] - closes[i - 1]
            avg_gain = (avg_gain * (n - 1) + (d if d > 0 else 0.0)) / n
            avg_loss = (avg_loss * (n - 1) + (-d if d < 0 else 0.0)) / n
        if avg_loss == 0.0:
            return 100.0
        return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)

    def _open(self, ctx):
        """market -> ('long'|'short', size_units) for current open positions."""
        out = {}
        for p in ctx.positions:
            if isinstance(p, dict):
                mk, sd, sz = p.get("market"), p.get("side"), p.get("size")
            else:
                mk, sd, sz = getattr(p, "market", None), getattr(p, "side", None), getattr(p, "size", None)
            sd = getattr(sd, "value", sd)
            out[mk] = (str(sd).lower(), sz)
        return out

    def _price(self, ctx, m):
        cs = ctx.get_candles(m, 1)
        return cs[-1].close if cs else None

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # Rebalance on a fixed hourly grid only.
        if candle.ts % (self.rebalance_h * 3600) != 0:
            return Signal.HOLD

        markets = list(ctx.markets) if hasattr(ctx, "markets") else []
        rsis = {}
        for m in markets:
            cs = ctx.get_candles(m, self.period + 2)
            r = self._rsi([c.close for c in cs])
            if r is not None:
                rsis[m] = r
        if len(rsis) < 2 * self.k:
            return Signal.HOLD

        ranked = sorted(rsis, key=lambda m: rsis[m])
        longs = set(ranked[: self.k])              # most oversold
        shorts = set(ranked[-self.k:])             # most overbought
        target = {m: "long" for m in longs}
        target.update({m: "short" for m in shorts})

        equity = ctx.account.equity
        if equity <= 0:
            return Signal.HOLD
        notional = (equity * 0.95) / (2 * self.k)  # per leg; gross ~0.95x equity

        held = self._open(ctx)
        # Close anything not in target or on the wrong side.
        for m, (sd, _) in held.items():
            if target.get(m) != sd:
                ctx.close_position(m)
        # Open new / correct-side targets that we are not already holding.
        for m, want in target.items():
            if held.get(m, (None,))[0] == want:
                continue
            px = self._price(ctx, m)
            if not px:
                continue
            size = notional / px
            if size > 0:
                ctx.market_order(m, Side.LONG if want == "long" else Side.SHORT, size)

        return Signal.HOLD
