"""Dollar-neutral alt-panel betting-against-MARKET-beta (BTC factor).

Within a 16-name alt-perp panel, rank names by rolling beta of daily returns to
BTC-PERP daily returns (the crypto market factor). Long the lowest-beta names,
short the highest-beta names, equal-dollar, rebalanced weekly. Leverage-seeking
perp traders express directional crypto exposure by crowding the highest-BTC-beta
alts (the perp IS the leverage vehicle and high-beta alts give the most bang per
margin dollar), so high-market-beta names are structurally over-priced relative
to low-beta names. This is the canonical Frazzini-Pedersen construction with BTC
as the single market factor (distinct from a panel-relative beta). Daily returns
are aggregated in-strategy from the hourly feed so the construct is identical
under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBetAgainstBtcBeta(Strategy):
    """Long bottom-K / short top-K alt perps by rolling beta to BTC returns."""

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
    FACTOR = "BTC-PERP"

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        beta_window_days: int = 90,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.beta_window_days = beta_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltBetAgainstBtcBeta(w{self.beta_window_days}d,"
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

    def _daily_rets_on_grid(
        self, ctx, market: str, grid: List[int], lookback_hours: int
    ) -> Optional[np.ndarray]:
        candles = ctx.get_candles(market, lookback=lookback_hours)
        if not candles:
            return None
        dc = self._daily_closes(candles)
        if any(d not in dc for d in grid):
            return None
        row = [dc[d] for d in grid]
        if any(p <= 0 for p in row):
            return None
        return np.diff(np.log(np.array(row, dtype=float)))

    def _btc_betas(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Beta of each available name's daily returns to BTC daily returns over
        the trailing window. Fixed calendar-day grid ending at the last fully
        completed UTC day; names missing any grid day are skipped this rebalance."""
        need_days = self.beta_window_days + 1  # closes -> beta_window returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        btc = self._daily_rets_on_grid(ctx, self.FACTOR, grid, lookback_hours)
        if btc is None:
            return None
        btc_c = btc - btc.mean()
        var_btc = float(np.dot(btc_c, btc_c))
        if var_btc <= 0.0:
            return None

        betas: Dict[str, float] = {}
        for m in self.MARKETS:
            r = self._daily_rets_on_grid(ctx, m, grid, lookback_hours)
            if r is None:
                continue
            r_c = r - r.mean()
            betas[m] = float(np.dot(r_c, btc_c) / var_btc)

        if len(betas) < self.MIN_NAMES:
            return None
        return betas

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

        betas = self._btc_betas(ctx, current_day=ts // 86400)
        if betas is None:
            return Signal.HOLD

        ranked = sorted(betas, key=betas.get)
        longs = set(ranked[: self.n_legs])
        shorts = set(ranked[-self.n_legs :])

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
