"""BtcFundingZTrend — FOLLOW Hyperliquid BTC-PERP funding-LEVEL z-score extremes.

Continuation, not reversion: when the current HL hourly funding rate is extremely
high vs its own trailing distribution (z >= +enter_z), directional conviction /
leveraged inflows are strong and BTC-PERP CONTINUES UP; symmetric on the downside.
Go WITH the funding extreme; hold while the regime persists; exit on neutralize.

Hysteresis (enter band wider than exit band) keeps the position in a regime and
makes fills deterministic for bridge reproducibility.

Imports: flint, typing only.
"""
from __future__ import annotations

from typing import List, Optional

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_BTC = "BTC-PERP"


class BtcFundingZTrend(Strategy):
    """Follow BTC-PERP with the funding-LEVEL z-score (HL hourly funding)."""

    def __init__(
        self,
        window_h: int = 336,
        enter_z: float = 1.5,
        exit_z: float = 0.5,
        position_size_pct: float = 0.9,
    ) -> None:
        self.window_h = int(window_h)
        self.enter_z = float(enter_z)
        self.exit_z = float(exit_z)
        self.position_size_pct = float(position_size_pct)
        self._current_side: Optional[Side] = None
        self._last_eval_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcFundingZTrend("
            f"w{self.window_h}h,ez{self.enter_z:.1f},xz{self.exit_z:.1f})"
        )

    def reset(self) -> None:
        self._current_side = None
        self._last_eval_ts = None

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None or candle.market != _BTC:
            return Signal.HOLD

        ts = int(candle.ts)
        if self._last_eval_ts is not None and ts == self._last_eval_ts:
            return Signal.HOLD
        self._last_eval_ts = ts

        raw_rates = ctx.get_funding_rates(_BTC, lookback=self.window_h * 4)
        if not raw_rates:
            return Signal.HOLD

        seen: set = set()
        rates_sorted: list = []
        for tup in raw_rates:
            if not tup or len(tup) < 2:
                continue
            rts = int(tup[0])
            r = float(tup[1])
            if rts in seen:
                continue
            seen.add(rts)
            rates_sorted.append((rts, r))

        if len(rates_sorted) < self.window_h:
            return Signal.HOLD

        window = [r for _, r in rates_sorted[-self.window_h :]]
        n = len(window)
        mean = sum(window) / float(n)
        var = sum((r - mean) ** 2 for r in window) / float(n)
        std = var ** 0.5
        if std <= 0.0:
            return Signal.HOLD

        cur = window[-1]
        z = (cur - mean) / std

        # FOLLOW the extreme: high funding -> LONG, low funding -> SHORT.
        if z >= self.enter_z:
            target_side: Optional[Side] = Side.LONG
        elif z <= -self.enter_z:
            target_side = Side.SHORT
        else:
            target_side = None

        if self._current_side is not None:
            if self._current_side == Side.LONG:
                if z <= -self.enter_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    # fall through to re-enter SHORT
                elif z < self.exit_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    return Signal.HOLD
                else:
                    return Signal.HOLD
            else:  # held SHORT
                if z >= self.enter_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    # fall through to re-enter LONG
                elif z > -self.exit_z:
                    ctx.close_position(_BTC)
                    self._current_side = None
                    return Signal.HOLD
                else:
                    return Signal.HOLD

        if target_side is None:
            return Signal.HOLD

        btc_close = float(candle.close)
        if btc_close <= 0.0:
            return Signal.HOLD

        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 10_000.0
        size = (float(equity) * self.position_size_pct) / btc_close
        if size <= 0:
            return Signal.HOLD

        ctx.market_order(_BTC, target_side, size)
        self._current_side = target_side
        return Signal.HOLD
