"""Dollar-neutral alt-panel frog-in-the-pan momentum.

Within a 16-name alt-perp panel, momentum is traded ONLY in names whose
formation-window path was smooth (low information discreteness). For each
name compute formation cumulative return PRET and information discreteness
ID = sign(PRET) * (frac_down_days - frac_up_days): a smooth uptrend or
downtrend has ID < 0, a jumpy path has ID >= 0. Keep the smoother half
(ID below panel median), then long the top-K by PRET / short the bottom-K,
equal-dollar, rebalanced weekly. Mechanism: limited-attention retail
under-reacts to continuous (smooth) information in low-ADV alts; salient
jumpy moves are already priced. Daily returns are aggregated in-strategy
from the hourly feed so the construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltFrogInThePan(Strategy):
    """Long smooth-winners / short smooth-losers across an alt-perp panel."""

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
        formation_days: int = 21,
        rebalance_hours: int = 168,
        n_legs: int = 2,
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
            f"AltFrogInThePan(W{self.formation_days}d,"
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

    def _panel_signals(self, ctx, current_day: int):
        """Return (pret, idisc) dicts over the trailing formation grid ending
        at the last fully completed UTC day. Names missing any grid day are
        skipped. None if breadth < MIN_NAMES."""
        need_days = self.formation_days + 1  # closes -> formation_days returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        pret: Dict[str, float] = {}
        idisc: Dict[str, float] = {}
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
            r = np.diff(np.log(np.array(row, dtype=float)))  # formation_days returns
            if r.size == 0:
                continue
            cum = float(r.sum())
            if cum == 0.0:
                continue
            frac_up = float(np.mean(r > 0))
            frac_dn = float(np.mean(r < 0))
            pret[m] = cum
            idisc[m] = (1.0 if cum > 0 else -1.0) * (frac_dn - frac_up)

        if len(pret) < self.MIN_NAMES:
            return None
        return pret, idisc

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

        sig = self._panel_signals(ctx, current_day=ts // 86400)
        if sig is None:
            return Signal.HOLD
        pret, idisc = sig

        # Eligible = smoother half (ID below panel median).
        med = float(np.median(list(idisc.values())))
        eligible = [m for m in pret if idisc[m] <= med]
        if len(eligible) < 2 * self.n_legs:
            return Signal.HOLD

        ranked = sorted(eligible, key=lambda m: pret[m])
        shorts = set(ranked[: self.n_legs])         # lowest momentum (smooth losers)
        longs = set(ranked[-self.n_legs :])         # highest momentum (smooth winners)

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
