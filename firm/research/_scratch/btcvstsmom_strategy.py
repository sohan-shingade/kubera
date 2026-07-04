"""BTC vol-scaled time-series momentum.

Long when the trailing ~2-week log return is positive, short when negative;
target exposure is inversely scaled by trailing realized volatility (vol
targeting), grid-snapped and rebalanced only on band breaches with a min-hold
so turnover stays low and fills are deterministic.

Trend-following premium: levered perp desks and vol-target CTAs add into
established moves and de-risk in high-rv states; the inverse-vol overlay cuts
exposure exactly when crash risk concentrates, raising realized Sharpe over
plain TSMOM. Behavioral/capacity stickiness keeps the premium alive.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcVolScaledTSMom(Strategy):
    """Vol-scaled time-series momentum on BTC-PERP."""

    EXEC_MARKET = "BTC-PERP"
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        lookback: int = 336,      # trailing hours for the momentum sign
        vol_window: int = 168,    # trailing hours for realized vol
        target_rv: float = 0.012, # per-bar rv that maps to 1.0x exposure
        cap: float = 1.5,         # max inverse-vol exposure
        grid: float = 0.5,        # snap exposure to this grid
        rebal_band: float = 0.5,  # rebalance only if |target-current| >= band
        vol_scale: bool = True,   # False => plain +/-1 TSMOM (control)
    ):
        self.lookback = lookback
        self.vol_window = vol_window
        self.target_rv = target_rv
        self.cap = cap
        self.grid = grid
        self.rebal_band = rebal_band
        self.vol_scale = vol_scale
        self._closes: deque = deque()
        self._rets: deque = deque()
        self._sum: float = 0.0
        self._sumsq: float = 0.0
        self._prev_close: Optional[float] = None
        self._exposure: float = 0.0   # signed grid exposure currently held
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        tag = "vs" if self.vol_scale else "plain"
        return (
            f"BtcVolScaledTSMom(L{self.lookback}h,V{self.vol_window}h,"
            f"{tag},cap{self.cap:g},g{self.grid:g})"
        )

    def reset(self) -> None:
        self._closes = deque()
        self._rets = deque()
        self._sum = 0.0
        self._sumsq = 0.0
        self._prev_close = None
        self._exposure = 0.0
        self._entry_ts = None

    def _update(self, close: float):
        """Push a bar; return (mom_sign_return, realized_vol) or (None, None)."""
        self._closes.append(close)
        if len(self._closes) > self.lookback + 1:
            self._closes.popleft()

        if self._prev_close is not None and self._prev_close > 0 and close > 0:
            r = math.log(close / self._prev_close)
            self._rets.append(r)
            self._sum += r
            self._sumsq += r * r
            if len(self._rets) > self.vol_window:
                old = self._rets.popleft()
                self._sum -= old
                self._sumsq -= old * old
        self._prev_close = close

        if len(self._closes) < self.lookback + 1:
            return None, None
        if len(self._rets) < self.vol_window:
            return None, None

        mom = math.log(self._closes[-1] / self._closes[0])
        n = len(self._rets)
        mean = self._sum / n
        var = max(self._sumsq / n - mean * mean, 0.0)
        rv = var ** 0.5
        return mom, rv

    def _target_exposure(self, mom: float, rv: float) -> float:
        if mom == 0.0:
            return 0.0
        sign = 1.0 if mom > 0 else -1.0
        if not self.vol_scale:
            mag = 1.0
        elif rv <= 0:
            mag = self.cap
        else:
            mag = min(self.target_rv / rv, self.cap)
        raw = sign * mag
        # snap to grid
        snapped = round(raw / self.grid) * self.grid
        return snapped

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        mom, rv = self._update(candle.close)
        if mom is None:
            return Signal.HOLD

        tgt = self._target_exposure(mom, rv)
        if abs(tgt - self._exposure) < self.rebal_band:
            return Signal.HOLD

        ts = candle.ts
        if (
            self._exposure != 0.0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.MIN_HOLD_HOURS * 3600
        ):
            return Signal.HOLD

        price = candle.close
        if price <= 0:
            return Signal.HOLD

        if self._exposure != 0.0:
            ctx.close_position(self.EXEC_MARKET)
            self._exposure = 0.0
            self._entry_ts = None

        if tgt != 0.0:
            size = abs(tgt) * ctx.account.equity / price
            if size > 0:
                side = Side.LONG if tgt > 0 else Side.SHORT
                ctx.market_order(self.EXEC_MARKET, side, size)
                self._exposure = tgt
                self._entry_ts = ts
        return Signal.HOLD
