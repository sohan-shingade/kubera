"""Volatility-regime-gated short-horizon reversion on a single alt perp.

Unconditionally, alt-perp short-horizon moves CONTINUE (information diffusion +
crowded one-way leverage), so a naive fade loses. But in the HIGH realized-vol
regime the move generator changes: spikes are driven by cascade de-leveraging —
the Hyperliquid liquidation engine force-sells (or force-buys) levered retail
inventory into thin books, overshooting fair value. HLP and a handful of desks
(Wintermute/Galaxy) absorb the price-insensitive forced flow and reprice it back
over the next day, earning the snapback. So we fade the trailing h-bar move ONLY
when trailing realized vol sits in its high regime (top tercile of its own
trailing distribution); in the calm regime we stay flat. Position is vol-scaled
at entry and re-evaluated once per h bars (low, deterministic turnover).
"""

from collections import deque
from typing import List, Optional

import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltVolRegimeReversion(Strategy):
    """Fade trailing h-bar alt move only in the high realized-vol regime."""

    EXEC_MARKET = "SEI-PERP"

    def __init__(
        self,
        h: int = 24,              # reversion horizon AND hold, in hours
        vol_hours: int = 168,     # trailing window for realized-vol estimate
        gate_pct: float = 70.0,   # percentile of trailing vol distribution = "high regime"
        gate_win: int = 2160,     # trailing window (90d) the percentile is taken over
        target_vol: float = 0.50, # annualized vol target for the position
        size_cap: float = 2.0,    # max gross leverage
    ):
        self.h = h
        self.vol_hours = vol_hours
        self.gate_pct = gate_pct
        self.gate_win = gate_win
        self.target_vol = target_vol
        self.size_cap = size_cap
        self._closes: deque = deque(maxlen=h + 1)
        self._rets: deque = deque(maxlen=vol_hours)
        self._volhist: deque = deque(maxlen=gate_win)
        self._prev_close: Optional[float] = None
        self._pos: int = 0           # -1 short, 0 flat, +1 long
        self._i: int = 0             # bar counter since reset

    @property
    def name(self) -> str:
        return (
            f"AltVolRegimeReversion({self.EXEC_MARKET},h{self.h},"
            f"v{self.vol_hours}h,g{self.gate_pct:.0f}p,tv{self.target_vol:.2f})"
        )

    def reset(self) -> None:
        self._closes = deque(maxlen=self.h + 1)
        self._rets = deque(maxlen=self.vol_hours)
        self._volhist = deque(maxlen=self.gate_win)
        self._prev_close = None
        self._pos = 0
        self._i = 0

    def _ann_vol(self) -> Optional[float]:
        if len(self._rets) < self.vol_hours:
            return None
        n = len(self._rets)
        mean = sum(self._rets) / n
        var = sum((r - mean) ** 2 for r in self._rets) / n
        if var <= 0:
            return None
        return math.sqrt(var) * math.sqrt(24.0 * 365.0)

    @staticmethod
    def _pct(sorted_vals, p):
        # linear-interpolation percentile on an already-sorted list
        if not sorted_vals:
            return None
        if len(sorted_vals) == 1:
            return sorted_vals[0]
        k = (len(sorted_vals) - 1) * (p / 100.0)
        lo = int(math.floor(k))
        hi = int(math.ceil(k))
        if lo == hi:
            return sorted_vals[lo]
        return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)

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
        self._i += 1

        ann_vol = self._ann_vol()
        if ann_vol is not None:
            self._volhist.append(ann_vol)

        # warmups: full reversion lookback, full vol window, full gate window
        if len(self._closes) <= self.h:
            return Signal.HOLD
        if ann_vol is None:
            return Signal.HOLD
        if len(self._volhist) < self.gate_win:
            return Signal.HOLD

        # re-evaluate once per h bars only (deterministic, low turnover)
        if self._i % self.h != 0:
            return Signal.HOLD

        thr = self._pct(sorted(self._volhist), self.gate_pct)
        high_regime = ann_vol >= thr

        ref = self._closes[0]   # close h bars ago (deque maxlen = h+1)
        past = math.log(close / ref) if (ref > 0 and close > 0) else 0.0

        target = 0
        if high_regime and past != 0.0:
            target = -1 if past > 0 else 1   # contrarian

        if target == self._pos:
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0

        if target != 0 and close > 0:
            frac = min(self.target_vol / ann_vol, self.size_cap)
            size = frac * ctx.account.equity / close
            if size > 0:
                side = Side.LONG if target == 1 else Side.SHORT
                ctx.market_order(self.EXEC_MARKET, side, size)
                self._pos = target
        return Signal.HOLD
