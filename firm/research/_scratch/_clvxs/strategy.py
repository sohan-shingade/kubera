"""Dollar-neutral cross-sectional close-location-value (CLV) reversion.

Within a 16-name alt-perp panel, rank names by their smoothed daily CLV over
the trailing window. CLV = ((close - low) - (high - close)) / (high - low) in
[-1, +1]: near -1 means the bar closed on its low (impatient taker selling
absorbed into the close), near +1 means it closed on its high.

Go LONG the lowest-CLV names (closed weakest within their own range, a
liquidity-provision discount that mean-reverts) and SHORT the highest-CLV
names, equal-dollar, dollar-neutral, rebalanced weekly. Daily OHLC is
aggregated in-strategy from the hourly feed so the construct is identical under
hourly re-runs; weekly rebalance keeps turnover low (~3x/yr) for
fill-pipeline-deterministic re-runs.

Mechanism: Nagel (2012) liquidity-provision premium. Building it cross-
sectionally and dollar-neutral cancels market beta and the directional
drawdown that killed the single-market BTC version (sig_btcclvrev613).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltClvReversion(Strategy):
    """Long bottom-K / short top-K alt perps by smoothed daily CLV."""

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
        smooth_days: int = 7,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.smooth_days = smooth_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltClvReversion(sm{self.smooth_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_ohlc(self, candles: List[Candle]) -> Dict[int, tuple]:
        """Map UTC day index -> (high, low, close) aggregated from hourly bars."""
        hi: Dict[int, float] = {}
        lo: Dict[int, float] = {}
        cl: Dict[int, float] = {}
        for c in candles:
            d = c.ts // 86400
            hi[d] = c.high if d not in hi else max(hi[d], c.high)
            lo[d] = c.low if d not in lo else min(lo[d], c.low)
            cl[d] = c.close  # candles are time-ordered; last wins -> daily close
        return {d: (hi[d], lo[d], cl[d]) for d in cl}

    def _smoothed_clv(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Mean daily CLV over the trailing smooth_days fully-completed UTC days,
        on a fixed calendar grid ending at yesterday. Names missing any grid day
        are skipped. None if breadth < MIN_NAMES."""
        grid = list(range(current_day - self.smooth_days, current_day))
        lookback_hours = (self.smooth_days + 10) * 24

        out: Dict[str, float] = {}
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            ohlc = self._daily_ohlc(candles)
            if any(d not in ohlc for d in grid):
                continue
            clvs = []
            ok = True
            for d in grid:
                h, l, c = ohlc[d]
                rng = h - l
                if rng <= 0:
                    ok = False
                    break
                clvs.append(((c - l) - (h - c)) / rng)
            if not ok:
                continue
            out[m] = float(np.mean(clvs))

        if len(out) < self.MIN_NAMES:
            return None
        return out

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

        clv = self._smoothed_clv(ctx, current_day=ts // 86400)
        if clv is None:
            return Signal.HOLD

        ranked = sorted(clv, key=clv.get)  # ascending: lowest CLV first
        longs = set(ranked[: self.n_legs])      # closed weakest -> long
        shorts = set(ranked[-self.n_legs :])    # closed strongest -> short

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        # Close positions that left the book or flipped side; keep the rest.
        held = {}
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
