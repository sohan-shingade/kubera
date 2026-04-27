"""SOL-PERP hourly volume-confirmed thrust CONTINUATION.

Hypothesis: Hourly SOL-PERP bars whose true range exceeds ~2.5 sigma of
the trailing 14-day TR distribution AND whose volume exceeds 1.5 sigma of
the trailing 14-day volume distribution AND whose close sits in the
extreme third of the bar range mark the START of a directional flow
event (info-driven taker imbalance — exchange-listing rumor, ETF flow,
SOL-ecosystem catalyst). The flow CONTINUES for the next ~3 hours as
discretionary and CTA followers extend exposure into the move; HL HLP
market-makers concede inventory progressively rather than fading. We
trade in the direction of the bar close at the next bar open and exit on
a fixed 3-hour timer; SOL-PERP execution on Hyperliquid.
"""
from typing import List, Optional

import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolThrustContinuation(Strategy):
    """Volume-confirmed thrust continuation on SOL-PERP hourly bars."""

    def __init__(
        self,
        tr_lookback: int = 336,
        vol_lookback: int = 336,
        tr_z_threshold: float = 2.5,
        vol_z_threshold: float = 1.5,
        close_loc_threshold: float = 0.67,
        hold_hours: int = 3,
        notional_pct: float = 0.5,
    ):
        self.tr_lookback = int(tr_lookback)
        self.vol_lookback = int(vol_lookback)
        self.tr_z_threshold = float(tr_z_threshold)
        self.vol_z_threshold = float(vol_z_threshold)
        self.close_loc_threshold = float(close_loc_threshold)
        self.hold_hours = int(hold_hours)
        self.notional_pct = float(notional_pct)
        self._tr_buf: List[float] = []
        self._vol_buf: List[float] = []
        self._open_bars: int = 0

    @property
    def name(self) -> str:
        return (
            f"SolThrustCont("
            f"tr{self.tr_lookback},trz{self.tr_z_threshold},"
            f"volz{self.vol_z_threshold},loc{self.close_loc_threshold},"
            f"h{self.hold_hours})"
        )

    def reset(self) -> None:
        self._tr_buf = []
        self._vol_buf = []
        self._open_bars = 0

    def _has_open_position(self, ctx) -> bool:
        for p in ctx.positions:
            if p.market == "SOL-PERP" and abs(p.size) > 1e-12:
                return True
        return False

    @staticmethod
    def _true_range(curr: Candle, prev_close: Optional[float]) -> float:
        hl = curr.high - curr.low
        if prev_close is None or prev_close <= 0:
            return float(hl)
        return float(max(hl, abs(curr.high - prev_close), abs(curr.low - prev_close)))

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        prev_close = history[-1].close if history else None
        tr = self._true_range(candle, prev_close)
        vol = float(candle.volume)

        self._tr_buf.append(tr)
        self._vol_buf.append(vol)
        if len(self._tr_buf) > self.tr_lookback:
            self._tr_buf = self._tr_buf[-self.tr_lookback:]
        if len(self._vol_buf) > self.vol_lookback:
            self._vol_buf = self._vol_buf[-self.vol_lookback:]

        if self._has_open_position(ctx):
            self._open_bars += 1
            if self._open_bars >= self.hold_hours:
                ctx.close_position("SOL-PERP")
                self._open_bars = 0
            return Signal.HOLD
        else:
            self._open_bars = 0

        if (
            len(self._tr_buf) < self.tr_lookback
            or len(self._vol_buf) < self.vol_lookback
        ):
            return Signal.HOLD

        tr_arr = np.asarray(self._tr_buf, dtype=float)
        vol_arr = np.asarray(self._vol_buf, dtype=float)
        tr_mean, tr_std = float(tr_arr.mean()), float(tr_arr.std())
        vol_mean, vol_std = float(vol_arr.mean()), float(vol_arr.std())
        if tr_std < 1e-12 or vol_std < 1e-12:
            return Signal.HOLD

        tr_z = (tr - tr_mean) / tr_std
        vol_z = (vol - vol_mean) / vol_std
        if tr_z < self.tr_z_threshold or vol_z < self.vol_z_threshold:
            return Signal.HOLD

        rng = candle.high - candle.low
        if rng <= 0:
            return Signal.HOLD
        clv = (candle.close - candle.low) / rng

        upper_gate = self.close_loc_threshold
        lower_gate = 1.0 - self.close_loc_threshold
        if lower_gate < clv < upper_gate:
            return Signal.HOLD

        equity = float(getattr(ctx.account, "equity", 0.0))
        if equity <= 0:
            return Signal.HOLD
        notional = self.notional_pct * equity
        size_units = notional / max(candle.close, 1e-9)
        if size_units <= 0:
            return Signal.HOLD

        # Continuation: bar close near high -> long; near low -> short.
        if clv >= upper_gate:
            ctx.market_order("SOL-PERP", Side.LONG, size_units, venue="hyperliquid")
        else:
            ctx.market_order("SOL-PERP", Side.SHORT, size_units, venue="hyperliquid")
        self._open_bars = 0
        return Signal.HOLD
