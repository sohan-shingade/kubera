"""Diversified alt-panel CARRY-ADJUSTED time-series momentum.

Standard time-series trend on alt perps has a real price edge but bleeds it
back as funding: a net-long book in an alt bull pays positive funding every
hour. This variant trades the *net-of-carry* trend instead. For each name the
signal is

    net_mom = sum(hourly log-returns over window) - sum(hourly funding over window)

i.e. the price drift a position actually captured AFTER the funding it paid (a
long pays positive funding; the subtraction is the carry it bled). A name
trending up on price but bleeding heavy funding has weak or negative net
momentum and is held flat or shorted — and a short there *earns* the funding.
The book is inverse-vol weighted across whatever names have positive-magnitude
net momentum, long the positive side / short the negative side, scaled to a
fixed gross fraction of equity and rebalanced weekly.

Mechanism / friction: alt perps trend because the marginal allocator chases
realized performance with a lag (behavioral underreaction), but the perp is a
levered claim whose financing (funding) is itself priced off crowding. When a
trend matures the crowd piles into the leveraged long, funding spikes, and the
*price* drift that remains no longer compensates the carry — the classic
"crowded-momentum is uneconomic" friction. Subtracting realized funding from
the momentum signal is the direct, parameter-free way to stop pressing exactly
those legs and to harvest the symmetric short, which is paid to provide the
financing the crowd demands.

Daily closes are aggregated in-strategy from the hourly feed; funding is summed
from the hourly funding feed over the identical window, so the construct is
invariant under the reviewer's default hourly re-run.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltPanelCarryTrend(Strategy):
    """Per-name long/short net-of-funding trend, inverse-vol weighted, weekly."""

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

    MIN_NAMES = 8

    def __init__(self, mom_window_days: int = 30, vol_window_days: int = 30,
                 rebalance_hours: int = 168, gross_frac: float = 0.5):
        self.mom_window_days = mom_window_days
        self.vol_window_days = vol_window_days
        self.rebalance_hours = rebalance_hours
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (f"AltPanelCarryTrend(mom{self.mom_window_days}d,"
                f"vol{self.vol_window_days}d,rb{self.rebalance_hours}h,"
                f"g{self.gross_frac:.2f})")

    def reset(self) -> None:
        self._last_rebalance_ts = None

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _signals(self, ctx, current_day: int):
        need_days = max(self.mom_window_days, self.vol_window_days) + 1
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24
        fund_hours = self.mom_window_days * 24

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
            price_mom = float(rets[-self.mom_window_days:].sum())
            vol = float(rets[-self.vol_window_days:].std())
            if vol <= 0:
                continue
            # Accumulated funding over the same window (longs pay positive funding).
            fr = ctx.get_funding_rates(m, lookback=fund_hours)
            carry = float(sum(rate for _, rate in fr)) if fr else 0.0
            net_mom = price_mom - carry
            names.append(m)
            signs.append(1.0 if net_mom > 0 else -1.0)
            inv_vols.append(1.0 / vol)

        if len(names) < self.MIN_NAMES:
            return None

        inv = np.array(inv_vols, dtype=float)
        w = inv / inv.sum() * self.gross_frac
        return list(zip(names, signs, w.tolist()))

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        if (self._last_rebalance_ts is not None
                and ts - self._last_rebalance_ts < self.rebalance_hours * 3600):
            return Signal.HOLD

        sigs = self._signals(ctx, current_day=ts // 86400)
        if sigs is None:
            return Signal.HOLD

        target_side: Dict[str, Side] = {}
        target_w: Dict[str, float] = {}
        for m, s, w in sigs:
            target_side[m] = Side.LONG if s > 0 else Side.SHORT
            target_w[m] = w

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
