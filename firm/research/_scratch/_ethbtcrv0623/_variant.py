"""ETH/BTC relative-value reversion.

Trades ETH-PERP based on the z-score of the ETH/BTC log-price ratio against its
trailing mean. When ETH is cheap vs BTC (ratio z low), go long ETH; when rich
(z high), go short ETH; flatten when the ratio reverts to its mean. Single-leg
ETH position (no two-leg dollar-neutral), so the bridge can render it.

Hysteresis (wide entry, tight exit band) keeps fills deterministic and turnover
honest. BTC is read cross-market via ctx.get_candles; only ETH is traded.
"""

from collections import deque
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthBtcRelValReversion(Strategy):
    """ETH/BTC ratio mean-reversion, single-leg ETH (long-short)."""

    def __init__(
        self,
        lookback: int = 336,
        entry_z: float = 2.0,
        exit_z: float = 0.25,
        btc_market: str = "BTC-PERP",
        capital_frac: float = 0.95,
    ):
        self.lookback = lookback
        self.entry_z = entry_z
        self.exit_z = exit_z
        self.btc_market = btc_market
        self.capital_frac = capital_frac
        self._ratios: deque = deque(maxlen=lookback)
        self._target = 0  # -1 short, 0 flat, +1 long

    @property
    def name(self) -> str:
        return f"EthBtcRelValReversion(L{self.lookback}h,z{self.entry_z},x{self.exit_z})"

    def reset(self) -> None:
        self._ratios = deque(maxlen=self.lookback)
        self._target = 0

    def _btc_close(self, ctx) -> Optional[float]:
        if ctx is None:
            return None
        bars = ctx.get_candles(self.btc_market, lookback=1)
        if not bars:
            return None
        return float(bars[-1].close)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        btc = self._btc_close(ctx)
        if btc is None or btc <= 0 or candle.close <= 0:
            return Signal.HOLD

        ratio = float(np.log(candle.close) - np.log(btc))
        self._ratios.append(ratio)

        # Need a full trailing window before trusting the z-score.
        if len(self._ratios) < self.lookback:
            return Signal.HOLD

        arr = np.asarray(self._ratios, dtype=float)
        mu = float(arr.mean())
        sd = float(arr.std())
        if sd <= 1e-12:
            return Signal.HOLD
        z = (ratio - mu) / sd

        # Decide desired exposure with hysteresis.
        prev = self._target
        if z <= -self.entry_z:
            self._target = 1            # ETH cheap vs BTC -> long ETH
        elif z >= self.entry_z:
            self._target = -1           # ETH rich vs BTC -> short ETH
        elif abs(z) <= self.exit_z:
            self._target = 0            # reverted -> flatten
        else:
            self._target = prev         # in the band -> hold

        if self._target == prev:
            return Signal.HOLD

        if ctx is None:
            return Signal.HOLD

        # Rebalance: close existing ETH exposure, then open the new side.
        for pos in ctx.positions:
            if pos.market == candle.market:
                ctx.close_position(candle.market)
                break

        if self._target != 0:
            equity = float(ctx.account.equity)
            size = (equity * self.capital_frac) / float(candle.close)
            if size > 0:
                side = Side.LONG if self._target == 1 else Side.SHORT
                ctx.market_order(candle.market, side, size)

        return Signal.HOLD
