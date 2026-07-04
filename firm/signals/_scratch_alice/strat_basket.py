"""Diversified asymmetric alt-perp SHORT-trend basket.

Single-name asymmetric short-trend (short an alt only while in a multi-week
downtrend, never long) earns persistent downside drift while collecting the
structurally-positive alt perp funding. The single-name version is noisy and
drawdown-heavy because any one alt's downtrend is lumpy. This pools the SAME
mechanism across a basket of liquid alts, equal-dollar sleeves, so that the
idiosyncratic timing noise of each name diversifies away while the common
downside-drift + funding-tailwind edge accumulates. Each name is sized by its
own trailing realized vol so no single high-vol name dominates the book.
"""

from typing import Dict, List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltAsymShortBasket(Strategy):
    """Short each alt only while in a multi-week downtrend; equal-dollar sleeves."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SUI-PERP",
        "XRP-PERP",
    ]
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        trend_hours: int = 336,
        vol_hours: int = 168,
        target_vol: float = 0.50,
        size_cap: float = 2.0,
    ):
        self.trend_hours = trend_hours
        self.vol_hours = vol_hours
        self.target_vol = target_vol
        self.size_cap = size_cap
        self._pos: Dict[str, int] = {}
        self._entry_ts: Dict[str, int] = {}

    @property
    def name(self) -> str:
        return (
            f"AltAsymShortBasket(N{len(self.MARKETS)},T{self.trend_hours}h,"
            f"V{self.vol_hours}h,tv{self.target_vol:.2f},cap{self.size_cap:.1f})"
        )

    def reset(self) -> None:
        self._pos = {}
        self._entry_ts = {}

    def _ann_vol(self, closes: List[float]) -> Optional[float]:
        if len(closes) < self.vol_hours + 1:
            return None
        rets = []
        for i in range(len(closes) - self.vol_hours, len(closes)):
            p0, p1 = closes[i - 1], closes[i]
            if p0 > 0 and p1 > 0:
                rets.append(math.log(p1 / p0))
        if len(rets) < self.vol_hours:
            return None
        n = len(rets)
        mean = sum(rets) / n
        var = sum((r - mean) ** 2 for r in rets) / n
        if var <= 0:
            return None
        return math.sqrt(var) * math.sqrt(24.0 * 365.0)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        need = self.trend_hours + 1
        lookback = max(need, self.vol_hours + 1) + 5
        equity = ctx.account.equity
        sleeve = equity / len(self.MARKETS)

        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback)
            if not candles or len(candles) <= self.trend_hours:
                continue
            closes = [c.close for c in candles]
            close = closes[-1]
            ref = closes[-need]  # close trend_hours bars ago
            if close <= 0 or ref <= 0:
                continue
            ann_vol = self._ann_vol(closes)
            if ann_vol is None:
                continue

            downtrend = close < ref
            target = -1 if downtrend else 0
            cur = self._pos.get(m, 0)
            if target == cur:
                continue
            if (
                cur != 0
                and m in self._entry_ts
                and ts - self._entry_ts[m] < self.MIN_HOLD_HOURS * 3600
            ):
                continue

            if cur != 0:
                ctx.close_position(m)
                self._pos[m] = 0
                self._entry_ts.pop(m, None)

            if target == -1:
                frac = min(self.target_vol / ann_vol, self.size_cap)
                size = frac * sleeve / close
                if size > 0:
                    ctx.market_order(m, Side.SHORT, size)
                    self._pos[m] = -1
                    self._entry_ts[m] = ts
        return Signal.HOLD
