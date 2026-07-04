"""Dollar-neutral alt-panel risk-adjusted (information-ratio) momentum.

Within a 16-name alt-perp panel, rank names by the trailing information ratio
of daily returns (mean / std over the formation window) and go long the
highest-IR names, short the lowest-IR names, equal-dollar, rebalanced weekly.

RAW cross-sectional return momentum is dead on this panel: it concentrates the
long book in the highest-volatility lottery names, whose realized "momentum" is
mostly noise and whose crowded perp longs bleed funding. Ranking on return
PER UNIT OF RISK instead keeps the steady-accumulation names (high IR, low
noise) and shorts the noisy high-vol names. The vol normalization is the whole
point — it is what separates this from raw momentum.

Daily returns are aggregated in-strategy from the hourly feed so the construct
is identical under hourly re-runs (deterministic, low-turnover rank book).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltRiskAdjMomentum(Strategy):
    """Long top-K / short bottom-K alt perps by trailing daily-return IR."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "BONK-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "JUP-PERP",
        "LINK-PERP",
        "OP-PERP",
        "PYTH-PERP",
        "RENDER-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "WIF-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        formation_days: int = 30,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.formation_days = formation_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltRiskAdjMomentum(f{self.formation_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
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

    def _panel_irs(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Information ratio (mean/std of daily returns) of each available name
        over the trailing formation window. Uses a fixed calendar-day grid
        ending at the last fully completed UTC day; names missing any day on
        the grid are skipped this rebalance. None if breadth < MIN_NAMES."""
        need_days = self.formation_days + 1  # closes -> formation_days returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        irs: Dict[str, float] = {}
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if any(d not in dc for d in grid):
                continue
            row = [dc[d] for d in grid]
            if any(p <= 0 for p in row):
                continue
            rets = np.diff(np.log(np.array(row, dtype=float)))
            sd = float(rets.std())
            if sd <= 0.0:
                continue
            irs[m] = float(rets.mean()) / sd

        if len(irs) < self.MIN_NAMES:
            return None
        return irs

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

        irs = self._panel_irs(ctx, current_day=ts // 86400)
        if irs is None:
            return Signal.HOLD

        ranked = sorted(irs, key=irs.get)
        shorts = set(ranked[: self.n_legs])          # lowest IR
        longs = set(ranked[-self.n_legs :])          # highest IR

        target_side: Dict[str, Side] = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        # Close positions that left the book or flipped side; keep the rest.
        held: Dict[str, Side] = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        # Open new legs at equal-dollar notional.
        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m, side in target_side.items():
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
