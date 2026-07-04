"""BTC trend-gated funding-extreme fade with carry collection.

When BTC-PERP hourly funding sits ≥1.5 sigma from its trailing 168h mean, the
levered crowd is one-sided: the fade position receives the extreme funding
every hour while held (regime-independent carry) and earns the positioning
unwind. A 168h price-trend gate skips fades against a strong established
trend in the funding-implied direction — the recorded failure mode is
repeatedly shorting a sustained funding-rich bull (Q1-2024 ETF ramp).
Pure 48h timed hold, one position, half-equity notional.
"""

from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BtcTrendGatedFundingFade(Strategy):
    """Fade ±1.5σ BTC funding extremes (168h z), unless 168h trend-z > ±2.0
    opposes the fade; hold 48h at 0.5x equity notional; collect carry."""

    MARKET = "BTC-PERP"
    FUNDING_WINDOW = 168
    TREND_RET_HOURS = 168
    TREND_VOL_HOURS = 720

    def __init__(self, entry_z: float = 1.5, gate_z: float = 2.0,
                 hold_hours: int = 48):
        self.entry_z = entry_z
        self.gate_z = gate_z
        self.hold_hours = hold_hours
        self._entry_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"BtcTrendGatedFundingFade(ez{self.entry_z},g{self.gate_z},"
            f"h{self.hold_hours}h)"
        )

    def reset(self) -> None:
        self._entry_ts = None

    def _funding_z(self, ctx) -> Optional[float]:
        rates = ctx.get_funding_rates(self.MARKET, lookback=self.FUNDING_WINDOW)
        if not rates or len(rates) < self.FUNDING_WINDOW:
            return None
        vals = np.array([r[1] for r in rates], dtype=float)
        sd = float(np.std(vals))
        if sd <= 0:
            return None
        return float((vals[-1] - vals.mean()) / sd)

    def _trend_z(self, candle: Candle, history: List[Candle]) -> Optional[float]:
        need = self.TREND_VOL_HOURS + 1
        if len(history) + 1 < need:
            return None
        closes = np.array(
            [c.close for c in history[-(need - 1):]] + [candle.close],
            dtype=float,
        )
        if not np.all(closes > 0):
            return None
        logc = np.log(closes)
        rets = np.diff(logc)
        vol = float(np.std(rets))
        if vol <= 0:
            return None
        ret_trend = float(logc[-1] - logc[-1 - self.TREND_RET_HOURS])
        return ret_trend / (vol * np.sqrt(self.TREND_RET_HOURS))

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts

        if any(p.market == self.MARKET for p in ctx.positions):
            if (
                self._entry_ts is not None
                and ts - self._entry_ts >= self.hold_hours * 3600
            ):
                ctx.close_position(self.MARKET)
                self._entry_ts = None
            return Signal.HOLD
        self._entry_ts = None

        fz = self._funding_z(ctx)
        if fz is None or abs(fz) < self.entry_z:
            return Signal.HOLD
        tz = self._trend_z(candle, history)
        if tz is None:
            return Signal.HOLD

        if fz > 0:
            # Crowded longs -> fade short, unless a strong uptrend persists.
            if tz > self.gate_z:
                return Signal.HOLD
            side = Side.SHORT
        else:
            # Crowded shorts -> fade long, unless a strong downtrend persists.
            if tz < -self.gate_z:
                return Signal.HOLD
            side = Side.LONG

        price = candle.close
        if price <= 0:
            return Signal.HOLD
        size = 0.5 * ctx.account.equity / price
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(self.MARKET, side, size)
        self._entry_ts = ts
        return Signal.HOLD
