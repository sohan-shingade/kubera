"""ETH high-vol short-horizon reversion (single-market, two-sided, regime-gated).

Fade ETH-PERP hourly overshoots ONLY while the market is in an elevated-volatility
regime. When the trailing 168h realized vol exceeds the trailing 720h realized vol,
hourly moves are dominated by forced flow — long/short liquidation cascades on perps
push price past fair value within the hour, market-makers widen then reload, and the
displaced inventory reverts once the margin-call cohort is exhausted. We measure the
overshoot as a 24h z-score of close vs its 24h SMA, go LONG when z is deeply negative
(down-overshoot) and SHORT when z is deeply positive (up-overshoot), and exit on a
timed hold or when z crosses back through 0. In calm regimes (rv_168 <= rv_720) ETH
trends, so symmetric fading there just pays fees against drift — the gate turns the
strategy OFF and it sits flat.

Mechanism participants/frictions: leveraged perp longs/shorts, exchange liquidation
engines, market-makers carrying unhedged inventory. The premium is the compensation
MMs/HLP demand for absorbing the cascade overshoot. Persists because leverage limits
and liquidation mechanics are fixed exchange parameters and the tail risk of fading a
cascade is capacity-limited — you cannot arb it away without taking the same risk.

Reproducibility notes:
- Hourly bars; CLOCK-INDEPENDENT — one decision per UTC hour, hold gated by candle.ts
  (not call count), so a duplicated primary bar cannot corrupt the holding clock.
- Defensive venue=='pyth' filter so a future multi-venue candle backfill cannot
  poison the price stream (see flint-bridge-multivenue-candle-dup).
- include_funding=True at backtest time: a two-sided ETH strategy pays/earns funding;
  headline Sharpe is net of 5bp taker fees AND funding.
- z, SMA, and both realized-vol windows are computed from history[:-1] + current
  close, all strictly trailing — no look-ahead.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthVolGatedReversion(Strategy):
    """Fade ETH 24h-z overshoots while short-term vol > long-term vol; timed exit."""

    PRIMARY = "ETH-PERP"

    def __init__(
        self,
        z_lb: int = 24,            # hours for SMA + std of close
        z_entry: float = 1.5,      # |z| beyond which we fade
        hold: int = 12,            # max hours to hold before forced flatten
        rv_short: int = 168,       # short realized-vol window (1 week)
        rv_long: int = 720,        # long realized-vol baseline (~1 month)
        gross_frac: float = 0.50,  # notional as fraction of equity
    ):
        self.z_lb = z_lb
        self.z_entry = z_entry
        self.hold = hold
        self.rv_short = rv_short
        self.rv_long = rv_long
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1
        self._side: Optional[Side] = None

    @property
    def name(self) -> str:
        return (
            f"EthVolGatedReversion(z{self.z_lb}h,e{self.z_entry:.1f},"
            f"H{self.hold}h,rv{self.rv_short}/{self.rv_long})"
        )

    def reset(self) -> None:
        self._last_hour = None
        self._hold_until = -1
        self._side = None

    def _closes(self, candles: List[Candle]) -> List[float]:
        """UTC-hour-deduped pyth closes, time-ordered."""
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 3600] = c.close
        return [out[h] for h in sorted(out)]

    def _realized_vol(self, closes: List[float], n: int) -> Optional[float]:
        if len(closes) < n + 1:
            return None
        seg = np.asarray(closes[-(n + 1):], dtype=float)
        rets = np.diff(np.log(seg))
        return float(np.std(rets))

    def _zscore(self, closes: List[float]) -> Optional[float]:
        if len(closes) < self.z_lb:
            return None
        seg = np.asarray(closes[-self.z_lb:], dtype=float)
        mu = float(np.mean(seg))
        sd = float(np.std(seg))
        if sd <= 0:
            return None
        return (seg[-1] - mu) / sd

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD  # one decision per UTC hour
        self._last_hour = hour

        closes = self._closes(list(history) + [candle])
        z = self._zscore(closes)
        in_position = any(p.market == self.PRIMARY for p in ctx.positions)

        # ---- manage an open position: exit on hold-expiry or z crossing 0 ----
        if in_position:
            crossed = (
                z is not None
                and self._side is not None
                and (
                    (self._side == Side.LONG and z >= 0.0)
                    or (self._side == Side.SHORT and z <= 0.0)
                )
            )
            if hour >= self._hold_until or crossed:
                ctx.close_position(self.PRIMARY)
                self._side = None
                self._hold_until = -1
            return Signal.HOLD

        # ---- flat: only enter while in an elevated-vol regime ----
        if z is None:
            return Signal.HOLD
        rv_s = self._realized_vol(closes, self.rv_short)
        rv_l = self._realized_vol(closes, self.rv_long)
        if rv_s is None or rv_l is None or rv_s <= rv_l:
            return Signal.HOLD  # calm regime -> stay flat

        price = candle.close
        equity = ctx.account.equity
        if price <= 0 or equity <= 0:
            return Signal.HOLD
        units = (self.gross_frac * equity) / price

        if z <= -self.z_entry:
            ctx.market_order(self.PRIMARY, Side.LONG, units)
            self._side = Side.LONG
            self._hold_until = hour + self.hold - 1
        elif z >= self.z_entry:
            ctx.market_order(self.PRIMARY, Side.SHORT, units)
            self._side = Side.SHORT
            self._hold_until = hour + self.hold - 1
        return Signal.HOLD
