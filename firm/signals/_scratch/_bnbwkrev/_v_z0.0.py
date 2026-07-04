"""BNB-PERP 1-week overreaction reversal (fade large 168h moves).

Alt perps overshoot on weekly horizons: a strong up-week is led by late
leverage-seeking retail piling into the perp (the dominant leverage vehicle),
and a strong down-week ends in forced de-leveraging of those same longs. The
marginal positioner at the end of a big week is the most fragile; the
liquidity counterparty (HLP vault, Wintermute/GSR market-maker inventory) fades
rather than chases and carries residual exposure into the next week, producing a
mean-reversion drift. We therefore FADE only the large 168h moves (overreaction,
not every week): when the trailing-week log return exceeds a volatility-scaled
threshold, enter the OPPOSITE sign, vol-scale the notional, and hold for a fixed
window. Flat otherwise. Continuous (any-bar) evaluation, not calendar-anchored.
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class WeeklyOverreactionReversal(Strategy):
    """Fade large 168h BNB-PERP moves; vol-scaled; fixed hold; flat otherwise."""

    EXEC_MARKET = "BNB-PERP"

    def __init__(
        self,
        rev_hours: int = 168,     # weekly look-back whose move we fade
        hold_hours: int = 168,    # fixed holding period
        z_thresh: float = 0.0,    # fade only |week ret| > z_thresh * trailing vol-of-week
        vol_hours: int = 336,     # window for the weekly-move volatility scale
        target_vol: float = 0.50, # annualized vol target for the position
        size_cap: float = 2.0,    # max gross leverage
    ):
        self.rev_hours = rev_hours
        self.hold_hours = hold_hours
        self.z_thresh = z_thresh
        self.vol_hours = vol_hours
        self.target_vol = target_vol
        self.size_cap = size_cap
        self._closes: deque = deque(maxlen=rev_hours + 1)
        self._wkrets: deque = deque(maxlen=vol_hours)   # rolling 168h log-returns for sigma
        self._rets: deque = deque(maxlen=vol_hours)      # hourly log-returns for ann-vol sizing
        self._prev_close: Optional[float] = None
        self._pos: int = 0           # -1 short, 0 flat, +1 long
        self._exit_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"WeeklyOverreactionReversal({self.EXEC_MARKET},R{self.rev_hours}h,"
            f"H{self.hold_hours}h,z{self.z_thresh:.1f},tv{self.target_vol:.2f})"
        )

    def reset(self) -> None:
        self._closes = deque(maxlen=self.rev_hours + 1)
        self._wkrets = deque(maxlen=self.vol_hours)
        self._rets = deque(maxlen=self.vol_hours)
        self._prev_close = None
        self._pos = 0
        self._exit_ts = None

    def _ann_vol(self) -> Optional[float]:
        if len(self._rets) < self.vol_hours:
            return None
        n = len(self._rets)
        mean = sum(self._rets) / n
        var = sum((r - mean) ** 2 for r in self._rets) / n
        if var <= 0:
            return None
        return math.sqrt(var) * math.sqrt(24.0 * 365.0)

    def _wk_sigma(self) -> Optional[float]:
        if len(self._wkrets) < self.vol_hours:
            return None
        n = len(self._wkrets)
        mean = sum(self._wkrets) / n
        var = sum((r - mean) ** 2 for r in self._wkrets) / n
        if var <= 0:
            return None
        return math.sqrt(var)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        close = candle.close
        if self._prev_close is not None and self._prev_close > 0 and close > 0:
            self._rets.append(math.log(close / self._prev_close))
        self._prev_close = close
        self._closes.append(close)

        if len(self._closes) > self.rev_hours:
            wk_ret = math.log(close / self._closes[0]) if self._closes[0] > 0 else 0.0
            self._wkrets.append(wk_ret)

        ts = candle.ts

        # Exit on timer.
        if self._pos != 0 and self._exit_ts is not None and ts >= self._exit_ts:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
            self._exit_ts = None

        if self._pos != 0:
            return Signal.HOLD  # hold until timer

        if len(self._closes) <= self.rev_hours:
            return Signal.HOLD
        ann_vol = self._ann_vol()
        wk_sig = self._wk_sigma()
        if ann_vol is None or wk_sig is None:
            return Signal.HOLD

        wk_ret = math.log(close / self._closes[0]) if self._closes[0] > 0 else 0.0
        if abs(wk_ret) < self.z_thresh * wk_sig:
            return Signal.HOLD

        # Fade: opposite sign of the weekly move.
        side = Side.SHORT if wk_ret > 0 else Side.LONG
        frac = min(self.target_vol / ann_vol, self.size_cap)
        size = frac * ctx.account.equity / close
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._pos = -1 if side == Side.SHORT else 1
        self._exit_ts = ts + self.hold_hours * 3600
        return Signal.HOLD
