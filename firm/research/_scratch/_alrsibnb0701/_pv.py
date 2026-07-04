from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class PythRsiReversion(Strategy):
    """Symmetric RSI reversion on PYTH-PERP: long oversold, short overbought,
    flat at the 50 midline. Fades short-horizon retail overreaction on the perp.

    Long/short by construction so it is regime-neutral (no long-only dip-buy
    flip in bear halves). Trades via ctx.market_order; single-market so it only
    uses the `history` closes for the RSI (Wilder-smoothed, trailing-only).
    """

    def __init__(self, period: int = 14, oversold: float = 30.0,
                 overbought: float = 70.0, exit_level: float = 50.0):
        self.period = period
        self.oversold = oversold
        self.overbought = overbought
        self.exit_level = exit_level

    @property
    def name(self) -> str:
        return f"PythRsiReversion(p{self.period},{int(self.oversold)}/{int(self.overbought)})"

    def reset(self) -> None:
        # No cross-fold state to clear; position lives in the engine, RSI is
        # recomputed from `history` each bar.
        pass

    def _rsi(self, closes: List[float]) -> Optional[float]:
        """Wilder RSI over self.period, trailing-only. Needs period+1 closes."""
        n = self.period
        if len(closes) < n + 1:
            return None
        gains = 0.0
        losses = 0.0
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
            gain = d if d > 0 else 0.0
            loss = -d if d < 0 else 0.0
            avg_gain = (avg_gain * (n - 1) + gain) / n
            avg_loss = (avg_loss * (n - 1) + loss) / n
        if avg_loss == 0.0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - 100.0 / (1.0 + rs)

    def _pos_side(self, ctx, market: str) -> Optional[str]:
        """Return "long"/"short"/None for the open position in `market`.

        The bridge runs the pure-Python path, where ctx.positions are
        PositionInfo objects (not dicts). Handle both to stay portable.
        """
        for p in ctx.positions:
            if isinstance(p, dict):
                mk = p.get("market")
                sd = p.get("side")
            else:
                mk = getattr(p, "market", None)
                sd = getattr(p, "side", None)
            if mk != market:
                continue
            sd = getattr(sd, "value", sd)  # Side enum -> "long"/"short"
            return str(sd).lower()
        return None

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        closes = [c.close for c in history]
        rsi = self._rsi(closes)
        if rsi is None:
            return Signal.HOLD

        mkt = candle.market
        side = self._pos_side(ctx, mkt)

        # One position at a time. A flip happens over two bars: exit to flat at
        # the midline, then re-enter at the next extreme. Never close+open on the
        # same bar (that stacks queued orders and over-levers).
        if side == "long":
            if rsi >= self.exit_level:
                ctx.close_position(mkt)
            return Signal.HOLD
        if side == "short":
            if rsi <= self.exit_level:
                ctx.close_position(mkt)
            return Signal.HOLD

        # Flat: open on an extreme. Size ~1x equity, no leverage.
        size = (ctx.account.equity * 0.95) / candle.close
        if size <= 0:
            return Signal.HOLD
        if rsi < self.oversold:
            ctx.market_order(mkt, Side.LONG, size)
        elif rsi > self.overbought:
            ctx.market_order(mkt, Side.SHORT, size)

        return Signal.HOLD
