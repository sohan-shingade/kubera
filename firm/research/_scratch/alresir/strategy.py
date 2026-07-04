"""Dollar-neutral alt-panel residual information-ratio momentum.

Within a 16-name alt-perp panel, neutralize each name's daily returns against
the equal-weight panel factor (rolling single-factor beta), then rank names by
the information ratio of the RESIDUAL return stream (residual mean / residual
std) over the formation window. Long the highest residual-IR names, short the
lowest, equal-dollar, rebalanced weekly.

Why residual-IR and not raw momentum/reversal: raw cross-sectional return
momentum AND reversal on this panel both sign-flip between the 2024 and 2025
halves — they are dominated by a shared market-beta regime, not by genuine
cross-sectional dispersion. Stripping the panel-beta component (the part every
alt shares) and ranking on RISK-ADJUSTED residual persistence isolates the
idiosyncratic flow: names being steadily accumulated on their own news/flow,
net of the market, keep outperforming their beta-implied path; names being
steadily distributed keep underperforming. The vol normalization (IR, not raw
residual return) down-weights the high-vol lottery names whose residuals are
mostly noise. The combination is what makes the sign stable across both halves.

Daily returns are aggregated in-strategy from the hourly feed on a fixed
calendar-day grid, and the book is a discrete weekly rank with no fractional
hysteresis, so re-runs are deterministic.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltResidualIRMomentum(Strategy):
    """Long top-K / short bottom-K alt perps by trailing residual-return IR."""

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
        formation_days: int = 20,
        rebalance_hours: int = 168,
        n_legs: int = 4,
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
            f"AltResidualIRMomentum(f{self.formation_days}d,"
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

    def _residual_irs(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """For each available name, beta-neutralize daily log returns against
        the equal-weight panel factor over the formation window, then return
        the information ratio (mean/std) of the residual stream.

        Uses a fixed calendar-day grid ending at the last completed UTC day;
        names missing any close on the grid are skipped this rebalance so the
        factor is built from a consistent name set. None if breadth < MIN_NAMES.
        """
        need_days = self.formation_days + 1  # closes -> formation_days returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        names: List[str] = []
        rows: List[List[float]] = []
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if any(d not in dc for d in grid):
                continue
            closes = [dc[d] for d in grid]
            if any(p <= 0 for p in closes):
                continue
            names.append(m)
            rows.append(closes)

        if len(names) < self.MIN_NAMES:
            return None

        R = np.diff(np.log(np.array(rows, dtype=float)), axis=1)  # N x T returns
        factor = R.mean(axis=0)                                   # equal-weight panel factor
        fc = factor - factor.mean()
        var_f = float(np.dot(fc, fc))

        irs: Dict[str, float] = {}
        for i, m in enumerate(names):
            ri = R[i]
            beta = float(np.dot(ri - ri.mean(), fc) / var_f) if var_f > 0.0 else 0.0
            resid = ri - beta * factor
            sd = float(resid.std())
            if sd <= 0.0:
                continue
            irs[m] = float(resid.mean()) / sd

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

        irs = self._residual_irs(ctx, current_day=ts // 86400)
        if irs is None:
            return Signal.HOLD

        ranked = sorted(irs, key=irs.get)
        shorts = set(ranked[: self.n_legs])          # lowest residual IR
        longs = set(ranked[-self.n_legs :])          # highest residual IR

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
