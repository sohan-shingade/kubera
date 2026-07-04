"""Short-only Donchian breakdown on an inverse-vol-weighted alt-perp index.

Per-name alt trend is dead in this firm's prior tests (idio vol drowns the
factor), but the panel's shared rotation factor trends — documented in the
approved alt PCA-residual signal, which must REMOVE that trending factor for
its reversion to work. This strategy trades the factor's DOWN legs only:
build an inverse-30d-vol-weighted daily log-return index of the 8 full-history
Hyperliquid alt perps; when the index prints a fresh N-day low, short the
whole basket at inverse-vol weights; exit after H days (a fresh low refreshes
the clock); an opposite (N-day high) break while short forces flat. Never long.

Why short-only: alt-perp funding is structurally positive (retail long bias),
so the short basket COLLECTS funding while deployed — carry and trend point the
same way. Down-moves also continue more reliably than up-moves: leveraged-long
liquidation cascades propagate through thin alt books and cross-margin
de-risking, and there is no liquid alt-index instrument to arb the move away.
The symmetric long/short version of this construct was bridge-tested first and
died on funding drag of the long legs (disclosed in the signal's prior-art).

Data note: the bridge feeds HOURLY candles by default. This class aggregates
internally to daily (last close per UTC day, current incomplete day dropped)
so it produces the same result whether fed hourly or daily bars.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Optional

import numpy as np

from flint.models import Candle, Side, Signal
from flint.strategy.base import Strategy

if TYPE_CHECKING:
    from flint.execution.context import ExecutionContext

_DAY = 86400
_PANEL = [
    "ARB-PERP", "AVAX-PERP", "BNB-PERP", "DOGE-PERP",
    "LINK-PERP", "SUI-PERP", "TIA-PERP", "XRP-PERP",
]


class AltIndexBreakdownShort(Strategy):
    """Short the 8-alt inverse-vol basket on fresh N-day index lows."""

    def __init__(
        self,
        channel_days: int = 5,
        hold_days: int = 3,
        vol_days: int = 30,
        gross_pct: float = 1.0,
    ) -> None:
        self.channel_days = channel_days
        self.hold_days = hold_days
        self.vol_days = vol_days
        self.gross_pct = gross_pct
        self._pos: int = 0
        self._days_in: int = 0
        self._last_day: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltIndexBreakdownShort(N{self.channel_days}d,H{self.hold_days}d,"
            f"v{self.vol_days}d,g{self.gross_pct})"
        )

    def reset(self) -> None:
        self._pos = 0
        self._days_in = 0
        self._last_day = None

    @classmethod
    def parameters(cls) -> dict:
        return {
            "channel_days": {"type": "int", "low": 3, "high": 15, "default": 5},
            "hold_days": {"type": "int", "low": 1, "high": 7, "default": 2},
        }

    # --- helpers -----------------------------------------------------------
    @staticmethod
    def _daily_closes(candles: List[Candle]) -> Dict[int, float]:
        """Last close per UTC day; deterministic under duplicate timestamps."""
        by_day: Dict[int, float] = {}
        for c in candles:
            by_day[c.ts // _DAY] = c.close
        return by_day

    def _index_levels(self, ctx: "ExecutionContext", today: int):
        """(index level series, latest inv-vol weights) or None if data short.

        Index = cumsum of inverse-30d-vol weighted daily log returns over the
        trailing channel+vol window. Weights for day t use vols of returns
        strictly before t (no lookahead).
        """
        need_days = self.vol_days + self.channel_days + 5
        lookback_bars = need_days * 24 + 48

        closes_by_mkt: Dict[str, Dict[int, float]] = {}
        for m in _PANEL:
            candles = ctx.get_candles(m, lookback=lookback_bars)
            if not candles:
                return None
            by_day = self._daily_closes(candles)
            by_day.pop(today, None)  # current day incomplete — drop
            closes_by_mkt[m] = by_day

        common = set.intersection(*(set(v.keys()) for v in closes_by_mkt.values()))
        days = sorted(common)
        if len(days) < self.vol_days + self.channel_days + 2:
            return None
        days = days[-(self.vol_days + self.channel_days + 2):]

        px = np.array(
            [[closes_by_mkt[m][d] for d in days] for m in _PANEL], dtype=np.float64
        )
        if np.any(px <= 0):
            return None
        rets = np.diff(np.log(px), axis=1)  # (8, T)
        T = rets.shape[1]
        if T < self.vol_days + self.channel_days + 1:
            return None

        w = np.zeros_like(rets)
        for t in range(T):
            if t < self.vol_days:
                w[:, t] = 1.0
            else:
                v = rets[:, t - self.vol_days:t].std(axis=1)
                v = np.where(v <= 1e-9, 1e-9, v)
                w[:, t] = 1.0 / v
        w = w / w.sum(axis=0, keepdims=True)

        idx = np.cumsum((w * rets).sum(axis=0))
        return idx, w[:, -1]

    def _retarget(self, ctx: "ExecutionContext", target: int, weights) -> None:
        """Close everything, then (if target short) open per-name short legs."""
        for m in _PANEL:
            pos = ctx.position(m)
            if pos is not None and (getattr(pos, "size", 0.0) or 0.0) != 0.0:
                ctx.close_position(m)
        if target == 0:
            return
        equity = float(ctx.account.equity)
        if equity <= 0:
            return
        for i, m in enumerate(_PANEL):
            notional = equity * self.gross_pct * float(weights[i])
            px_candles = ctx.get_candles(m, lookback=1)
            if not px_candles:
                continue
            px = float(px_candles[-1].close)
            if px <= 0:
                continue
            size = notional / px
            if size <= 0:
                continue
            ctx.market_order(m, Side.SHORT, size, tag="altidx_s")

    # --- main loop ---------------------------------------------------------
    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional["ExecutionContext"] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        today = candle.ts // _DAY
        if self._last_day is not None and today <= self._last_day:
            return Signal.HOLD  # act once per UTC day, on its first bar

        out = self._index_levels(ctx, today)
        if out is None:
            return Signal.HOLD
        idx, latest_w = out
        self._last_day = today

        N = self.channel_days
        cur = idx[-1]
        hi = idx[-N - 1:-1].max()
        lo = idx[-N - 1:-1].min()

        target = self._pos
        if self._pos != 0:
            self._days_in += 1
            if self._days_in >= self.hold_days:
                target = 0
        if cur <= lo:
            target = -1
        elif cur >= hi and self._pos < 0:
            target = 0  # opposite break ends the breakdown — go flat, never long

        if target != self._pos:
            self._retarget(ctx, target, latest_w)
            if target != 0:
                self._days_in = 0
            self._pos = target
        return Signal.HOLD
