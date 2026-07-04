"""Dollar-neutral alt-panel idiosyncratic-volatility (low-IVOL) anomaly.

Within a liquid alt-perp panel, regress each name's daily returns on the
equal-weight panel factor over a trailing window and take the residual standard
deviation (idiosyncratic vol). Long the lowest-IVOL names, short the highest-IVOL
names, equal-dollar, rebalanced weekly. High-IVOL perps attract lottery-seeking,
leverage-constrained retail flow (the perp is the lottery ticket), leaving them
structurally over-priced vs low-IVOL names. Daily returns aggregated in-strategy
from the feed so the construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltLowIdioVol(Strategy):
    """Long bottom-K / short top-K alt perps by trailing idiosyncratic vol."""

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

    MIN_NAMES = 8

    def __init__(
        self,
        ivol_window_days: int = 90,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.ivol_window_days = ivol_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltLowIdioVol(w{self.ivol_window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _ivols(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        need_days = self.ivol_window_days + 1
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        names: List[str] = []
        closes: List[List[float]] = []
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
            names.append(m)
            closes.append(row)

        if len(names) < self.MIN_NAMES:
            return None

        rets = np.diff(np.log(np.array(closes, dtype=float)), axis=1)  # N x T
        idx = rets.mean(axis=0)
        idx_c = idx - idx.mean()
        var_idx = float(np.dot(idx_c, idx_c))
        if var_idx <= 0.0:
            return None
        ivols: Dict[str, float] = {}
        for i, m in enumerate(names):
            r = rets[i]
            r_c = r - r.mean()
            beta = float(np.dot(r_c, idx_c) / var_idx)
            resid = r - beta * idx
            ivols[m] = float(np.std(resid))
        return ivols

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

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

        ivols = self._ivols(ctx, current_day=ts // 86400)
        if ivols is None:
            return Signal.HOLD

        ranked = sorted(ivols, key=ivols.get)  # ascending: low ivol first
        longs = set(ranked[: self.n_legs])
        shorts = set(ranked[-self.n_legs :])

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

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
