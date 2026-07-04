"""Single-market 48h Donchian channel breakout (long/short), one alt."""
from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class AltDonchianBreakout(Strategy):
    def __init__(self, channel_h: int = 48):
        self.channel_h = channel_h

    @property
    def name(self) -> str:
        return f"AltDonchianBreakout(ch{self.channel_h}h)"

    def reset(self) -> None:
        pass

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if len(history) < self.channel_h + 2:
            return Signal.HOLD
        prior = history[-(self.channel_h + 1):-1]   # exclude current bar
        upper = max(c.high for c in prior)
        lower = min(c.low for c in prior)
        px = history[-1].close
        if px > upper:
            return Signal.BUY
        if px < lower:
            return Signal.SELL
        return Signal.HOLD
