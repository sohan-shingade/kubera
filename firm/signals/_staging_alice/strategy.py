"""BTC-PERP UTC-weekday calendar bias.

Long BTC-PERP on Monday and Wednesday UTC days, short on Tuesday and
Thursday UTC days, flat over Friday-Sunday. Mechanism: structural
mid-week return asymmetry driven by (a) CME bitcoin futures' Friday
front-month settlement causing a Tuesday-Thursday hedge unwind from
basis-trading desks, (b) US-session macro events (CPI, FOMC) that
cluster on Tue/Wed and resolve into Wed/Thu close, (c) Asia-session
prop funds that re-risk on Monday open and de-risk into Friday close.
The setup is observed across BTC, SOL, ETH at daily granularity over
2023-11 → 2026-01 in the firm's Pyth candle store.
"""
from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class WeekdayCalendarBTC(Strategy):
    LONG_DOWS = (0, 2)
    SHORT_DOWS = (1, 3)
    EPOCH_DOW_OFFSET = 3

    def __init__(self, position_usd: float = 9000.0):
        self.position_usd = position_usd

    @property
    def name(self) -> str:
        return "WeekdayCalendarBTC(L:Mon+Wed,S:Tue+Thu)"

    def reset(self) -> None:
        pass

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None or candle.market != "BTC-PERP":
            return Signal.HOLD

        days_since_epoch = candle.ts // 86400
        dow = (days_since_epoch + self.EPOCH_DOW_OFFSET) % 7
        if dow in self.LONG_DOWS:
            target = Side.LONG
        elif dow in self.SHORT_DOWS:
            target = Side.SHORT
        else:
            target = None

        pos = ctx.position("BTC-PERP")
        cur_side = pos.side if pos is not None else None

        if cur_side == target:
            return Signal.HOLD

        if pos is not None:
            ctx.close_position("BTC-PERP")

        if target is not None:
            price = candle.close
            if price > 0:
                size = self.position_usd / price
                ctx.market_order("BTC-PERP", target, size, tag=f"dow{dow}")
        return Signal.HOLD
