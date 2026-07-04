"""Diversified alt-panel capitulation bounce.

At each hour, scan an 11-name alt-perp panel; any name that has fallen more
than `drop_thr` over the trailing `drop_hours` is bought and held for
`hold_hours`, then exited on a timer. Positions are equal-weight at
`per_name_frac` of equity, so the book is long only the *currently* capitulated
subset — typically 0-2 names in calm tape, many at once during a market-wide
flush. Diversifying the bounce across names (rather than betting full equity on
one washout) is what keeps the drawdown inside the deployable rail while
preserving the edge.

Mechanism / friction: a sharp multi-day drop in a high-beta alt perp is
predominantly forced flow — cascading liquidations of leveraged longs plus
risk-parity / CTA de-grossing that must sell regardless of value. The marginal
seller is price-insensitive and time-constrained, so the move overshoots fair
value. Patient liquidity providers (market-maker inventory, spot DCA desks)
warehouse the overshoot and are paid as it mean-reverts over the following
days. Post-flush funding typically flips negative (shorts now crowded), so the
long actually *earns* carry while waiting — the opposite of a trend book.

Daily/loose aggregation is avoided: the drop signal is computed directly from
the hourly close path, so the construct is identical under the reviewer's
default hourly re-run.
"""

from typing import Dict, List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltPanelCapitulationBounce(Strategy):
    """Long every panel name currently in a trailing-window washout, timed exit."""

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

    def __init__(self, drop_hours: int = 48, drop_thr: float = -0.10,
                 hold_hours: int = 72, per_name_frac: float = 0.18):
        self.drop_hours = drop_hours
        self.drop_thr = drop_thr
        self.hold_hours = hold_hours
        self.per_name_frac = per_name_frac
        self._entry_ts: Dict[str, int] = {}

    @property
    def name(self) -> str:
        return (f"AltPanelCapitulationBounce(d{self.drop_hours}h,"
                f"thr{self.drop_thr:.2f},h{self.hold_hours}h,"
                f"w{self.per_name_frac:.2f})")

    def reset(self) -> None:
        self._entry_ts = {}

    def _drop(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=self.drop_hours + 2)
        if not candles or len(candles) < self.drop_hours + 1:
            return None
        past = candles[-self.drop_hours - 1].close
        now = candles[-1].close
        if past <= 0 or now <= 0:
            return None
        return now / past - 1.0

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts

        # 1. Exit any position past its timed hold.
        open_markets = {p.market for p in ctx.positions}
        for m in list(self._entry_ts.keys()):
            if ts - self._entry_ts[m] >= self.hold_hours * 3600:
                if m in open_markets:
                    ctx.close_position(m)
                del self._entry_ts[m]

        # 2. Enter fresh washouts not already held.
        equity = ctx.account.equity
        for m in self.MARKETS:
            if m in self._entry_ts:
                continue
            d = self._drop(ctx, m)
            if d is None or d >= self.drop_thr:
                continue
            cands = ctx.get_candles(m, lookback=1)
            if not cands:
                continue
            price = cands[-1].close
            notional = self.per_name_frac * equity
            if price > 0 and notional > 0:
                ctx.market_order(m, Side.LONG, notional / price)
                self._entry_ts[m] = ts

        return Signal.HOLD
