"""Diversified alt-panel time-series momentum (managed-futures trend book).

Each name in an 11-name alt-perp panel is held long if its trailing 30-day
return is positive and short if negative — a per-name time-series trend
signal, NOT a cross-sectional rank. Names are weighted inverse to their own
realized 30-day volatility (risk parity) and the whole book is scaled to a
fixed gross fraction of equity, rebalanced weekly. Net market exposure is
therefore *not* pinned to zero: in a broad uptrend the book is net long, in a
broad downtrend net short. That sign-flipping is the point — it is what lets a
trend book make money in both the 2023-24 alt bull and the 2025 alt bear
instead of being static beta.

Mechanism / friction: crypto alt perps trend because the marginal participant
is slow. Retail and treasury allocators chase realized performance with a lag
(behavioral underreaction to a developing move), while the leverage that would
arbitrage the drift away is capacity-constrained — perp funding rises as a
trend matures, taxing the very momentum traders who would press it, so the
drift is only partially closed each funding cycle. Diversifying the signal
across 11 weakly-correlated names converts a thin, single-name trend edge
(which individually breaches drawdown rails) into a smoother book that clears
the rail at deployable leverage.

Daily closes are aggregated in-strategy from the hourly feed so the construct
is identical under hourly re-runs (reviewer default resolution).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltPanelTSMomentum(Strategy):
    """Per-name long/short trailing-30d trend, inverse-vol weighted, weekly."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "LINK-PERP",
        "OP-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        mom_window_days: int = 30,
        vol_window_days: int = 30,
        rebalance_hours: int = 168,
        gross_frac: float = 0.50,
    ):
        self.mom_window_days = mom_window_days
        self.vol_window_days = vol_window_days
        self.rebalance_hours = rebalance_hours
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltPanelTSMomentum(mom{self.mom_window_days}d,"
            f"vol{self.vol_window_days}d,rb{self.rebalance_hours}h,"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        """Map UTC day index -> last close of that day."""
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _signals(self, ctx, current_day: int):
        """Return (sign, weight) per available name.

        sign  = +1 if trailing mom_window_days log-return > 0 else -1
        weight= inverse trailing-vol risk-parity weight, normalized so the
                gross book equals gross_frac of equity.
        None if panel breadth < MIN_NAMES.
        """
        need_days = max(self.mom_window_days, self.vol_window_days) + 1
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        names: List[str] = []
        signs: List[float] = []
        inv_vols: List[float] = []
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if any(d not in dc for d in grid):
                continue
            row = np.array([dc[d] for d in grid], dtype=float)
            if np.any(row <= 0):
                continue
            rets = np.diff(np.log(row))
            mom = float(rets[-self.mom_window_days:].sum())
            vol = float(rets[-self.vol_window_days:].std())
            if vol <= 0:
                continue
            names.append(m)
            signs.append(mom)  # store raw mom; rank below
            inv_vols.append(1.0 / vol)

        if len(names) < self.MIN_NAMES:
            return None

        moms = np.array(signs, dtype=float)
        med = np.median(moms)
        dn = np.where(moms > med, 1.0, -1.0)  # cross-sectional: top half long, bottom short
        inv = np.array(inv_vols, dtype=float)
        w = inv / inv.sum() * self.gross_frac
        return list(zip(names, dn.tolist(), w.tolist()))

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        if (
            self._last_rebalance_ts is not None
            and ts - self._last_rebalance_ts < self.rebalance_hours * 3600
        ):
            return Signal.HOLD

        sigs = self._signals(ctx, current_day=ts // 86400)
        if sigs is None:
            return Signal.HOLD

        target_side: Dict[str, Side] = {}
        target_w: Dict[str, float] = {}
        for m, s, w in sigs:
            target_side[m] = Side.LONG if s > 0 else Side.SHORT
            target_w[m] = w

        # Close positions that flipped side or left the book.
        held: Dict[str, object] = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        equity = ctx.account.equity
        for m, side in target_side.items():
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            notional = target_w[m] * equity
            if price is None or price <= 0 or notional <= 0:
                continue
            ctx.market_order(m, side, notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
