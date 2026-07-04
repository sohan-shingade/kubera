from typing import List, Optional
from flint.strategy.base import Strategy
from flint.models import Candle, Signal


class FundingProbe(Strategy):
    def __init__(self):
        self.seen_fund = 0
        self.seen_none = 0
        self.max_hist = 0

    @property
    def name(self) -> str:
        return "FundingProbe"

    def reset(self) -> None:
        self.seen_fund = 0
        self.seen_none = 0
        self.max_hist = 0

    def on_candle(self, candle: Candle, history: List[Candle], ctx: Optional[object] = None) -> Signal:
        if ctx is not None:
            try:
                fr = ctx.get_funding_rates(candle.market, lookback=24)
                if fr:
                    self.seen_fund += 1
                    self.max_hist = max(self.max_hist, len(fr))
                else:
                    self.seen_none += 1
            except Exception:
                self.seen_none += 1
        return Signal.HOLD
