from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BnbRsiReversion(Strategy):
    """Symmetric RSI reversion on BNB-PERP: long oversold, short overbought,
    flat at the 50 midline. Fades short-horizon retail overreaction on the perp.

    Long/short by construction so it is regime-neutral (no long-only dip-buy
    flip in bear halves). Trades via ctx.market_order; single-market so it only
    uses the `history` closes for the RSI (Wilder-smoothed, trailing-only).
    """

    def __init__(self, period: int = 24, oversold: float = 20.0,
                 overbought: float = 80.0, exit_level: float = 50.0):
        self.period = period
        self.oversold = oversold
        self.overbought = overbought
        self.exit_level = exit_level

    @property
    def name(self) -> str:
        return f"BnbRsiReversion(p{self.period},{int(self.oversold)}/{int(self.overbought)})"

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
        # Seed average over the first `n` deltas.
        for i in range(1, n + 1):
            d = closes[i] - closes[i - 1]
            if d >= 0:
                gains += d
            else:
                losses -= d
        avg_gain = gains / n
        avg_loss = losses / n
        # Wilder smoothing over the remaining deltas.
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
        for p in ctx.positions:
            if isinstance(p, dict) and p.get("market") == market:
                return p.get("side")
        return None

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        # Trailing closes only (history[-1] IS the current candle in this bridge).
        closes = [c.close for c in history]
        rsi = self._rsi(closes)
        if rsi is None:
            return Signal.HOLD

        mkt = candle.market
        side = self._pos_side(ctx, mkt)

        if side is None:
            # Flat: enter on an extreme.
            if rsi < self.oversold:
                size = ctx.account.cash / candle.close
                if size > 0:
                    ctx.market_order(mkt, Side.LONG, size)
            elif rsi > self.overbought:
                size = ctx.account.cash / candle.close
                if size > 0:
                    ctx.market_order(mkt, Side.SHORT, size)
        elif side == "long":
            # Exit long at midline; flip straight to short on the far extreme.
            if rsi > self.overbought:
                ctx.close_position(mkt)
                size = ctx.account.cash / candle.close
                if size > 0:
                    ctx.market_order(mkt, Side.SHORT, size)
            elif rsi >= self.exit_level:
                ctx.close_position(mkt)
        elif side == "short":
            if rsi < self.oversold:
                ctx.close_position(mkt)
                size = ctx.account.cash / candle.close
                if size > 0:
                    ctx.market_order(mkt, Side.LONG, size)
            elif rsi <= self.exit_level:
                ctx.close_position(mkt)

        return Signal.HOLD
