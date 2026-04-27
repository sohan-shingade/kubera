"""SolFundingCarry — collect sustained funding by taking the receiving side.

Hypothesis: on Hyperliquid SOL-PERP, when the trailing 24h mean funding
rate is sustainably negative (shorts have been paying longs for a day),
go LONG and collect the carry. Mirror for sustainably positive (longs
paying), go SHORT. Exit when the trailing-mean sign flips.

Staging-only test. Single-asset, single-venue. Hourly bars on HL.
"""
from __future__ import annotations

import math
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolFundingCarry(Strategy):
    def __init__(
        self,
        avg_lookback: int = 24,
        threshold: float = 0.0,
        position_frac: float = 0.5,
    ) -> None:
        self.avg_lookback = int(avg_lookback)
        self.threshold = float(threshold)
        self.position_frac = float(position_frac)
        self.entry_side: Optional[Side] = None

    @property
    def name(self) -> str:
        return f"SolFundingCarry(lb={self.avg_lookback},thr={self.threshold})"

    def reset(self) -> None:
        self.entry_side = None

    def on_candle(self, candle, history, ctx=None):
        if ctx is None:
            return Signal.HOLD
        try:
            fr_hist = ctx.get_funding_rates("SOL-PERP", lookback=self.avg_lookback)
        except Exception:
            return Signal.HOLD
        if not fr_hist or len(fr_hist) < self.avg_lookback:
            return Signal.HOLD
        rates = np.asarray([float(r[1]) for r in fr_hist], dtype=float)
        if not np.isfinite(rates).all():
            return Signal.HOLD
        avg = float(np.mean(rates))

        # Determine target: sustained-negative funding → LONG (longs collect),
        #                   sustained-positive funding → SHORT (shorts collect).
        target: Optional[Side] = None
        if avg < -self.threshold:
            target = Side.LONG
        elif avg > self.threshold:
            target = Side.SHORT
        else:
            target = None

        # Manage position to match target.
        if self.entry_side is not None and target != self.entry_side:
            try: ctx.close_position("SOL-PERP")
            except Exception: pass
            self.entry_side = None

        if target is not None and self.entry_side is None:
            try: equity = float(ctx.account.equity)
            except Exception: return Signal.HOLD
            price = float(candle.close)
            if price <= 0 or equity <= 0: return Signal.HOLD
            size = (equity * self.position_frac) / price
            if size <= 0 or not math.isfinite(size): return Signal.HOLD
            try: ctx.market_order("SOL-PERP", target, size, tag="carry")
            except Exception: return Signal.HOLD
            self.entry_side = target
        return Signal.HOLD
