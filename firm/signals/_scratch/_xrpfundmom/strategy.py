"""XRP time-series momentum gated by uncrowded funding.

Mechanism: a multi-week XRP-PERP price trend is more likely to continue when it
is NOT being financed by crowded perp leverage. We take the sign of the trailing
14-day return, but only act on it when the current day's Hyperliquid funding is on
the SUPPORTIVE side of its trailing-30-day median for that trade direction:
  - go LONG an uptrend only when today's funding <= its 30d median (longs are not
    paying a crowded premium -> the move is spot/cash demand, not levered chasing);
  - go SHORT a downtrend only when today's funding >= its 30d median (shorts are
    not crowded -> room for continued unwind).
When funding sits on the crowded side of the trend (longs paying a fat premium /
shorts already piled in), we stand flat — that is the configuration that historically
mean-reverts and bleeds the naive trend follower via funding and reversal.

Daily decisions are taken once per UTC day off an in-strategy daily-close grid
built from the hourly history feed (ctx.get_candles is a stub on the single-market
backtest path, so price is read from `history`; funding is read via
ctx.get_funding_rates, which the single-market path serves). The construction is
identical whether the engine runs at hourly (reviewer default) or any other
resolution. XRP-PERP is a single-venue pyth perp (no 4-venue candle duplication);
a defensive venue=='pyth' filter is applied regardless.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class XrpFundingGatedMomentum(Strategy):
    """XRP TSMOM taken only when funding is on the supportive side of its median."""

    PRIMARY = "XRP-PERP"

    def __init__(
        self,
        mom_days: int = 14,
        fund_window_days: int = 30,
        gross_frac: float = 0.40,
    ):
        self.mom_days = mom_days
        self.fund_window_days = fund_window_days
        self.gross_frac = gross_frac
        self._last_day: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"XrpFundingGatedMomentum(M{self.mom_days}d,"
            f"F{self.fund_window_days}d,g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_day = None

    # --- helpers ---
    def _daily_closes(self, candle: Candle, history: List[Candle]) -> Dict[int, float]:
        """UTC-day index -> last pyth close of that day, built from the primary
        market's on_candle history (ctx.get_candles is a stub on the single-market
        path, so we read price from the history feed instead)."""
        out: Dict[int, float] = {}
        for c in list(history) + [candle]:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            out[c.ts // 86400] = c.close
        return out

    def _daily_funding(self, ctx, current_day: int) -> Optional[Dict[int, float]]:
        """UTC-day index -> summed hourly funding for that day, over a window long
        enough to cover the trailing-median lookback plus today."""
        need_days = self.fund_window_days + 2
        rates = ctx.get_funding_rates(self.PRIMARY, lookback=need_days * 24 + 48)
        if not rates:
            return None
        out: Dict[int, float] = {}
        for ts, rate in rates:
            out[ts // 86400] = out.get(ts // 86400, 0.0) + float(rate)
        return out

    def _target(
        self, candle: Candle, history: List[Candle], ctx, current_day: int
    ) -> Optional[int]:
        dc = self._daily_closes(candle, history)
        if current_day not in dc or (current_day - self.mom_days) not in dc:
            return None
        c_now = dc[current_day]
        c_then = dc[current_day - self.mom_days]
        if c_now <= 0 or c_then <= 0:
            return None
        mom = np.log(c_now) - np.log(c_then)
        d = 1 if mom > 0 else (-1 if mom < 0 else 0)
        if d == 0:
            return 0

        fd = self._daily_funding(ctx, current_day)
        if fd is None or current_day not in fd:
            return None
        window_days = [current_day - k for k in range(1, self.fund_window_days + 1)]
        fwin = [fd[day] for day in window_days if day in fd]
        if len(fwin) < self.fund_window_days // 2:
            return None
        fmed = float(np.median(fwin))
        f_now = fd[current_day]

        if d > 0 and f_now <= fmed:
            return +1
        if d < 0 and f_now >= fmed:
            return -1
        return 0

    # --- main ---
    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = candle.ts // 86400
        if self._last_day is not None and day == self._last_day:
            return Signal.HOLD
        self._last_day = day

        target = self._target(candle, history, ctx, current_day=day)
        if target is None:
            return Signal.HOLD

        cur_side: Optional[Side] = None
        for pos in list(ctx.positions):
            if pos.market == self.PRIMARY:
                cur_side = pos.side

        want = None
        if target > 0:
            want = Side.LONG
        elif target < 0:
            want = Side.SHORT

        if want is None:
            if cur_side is not None:
                ctx.close_position(self.PRIMARY)
            return Signal.HOLD

        if cur_side == want:
            return Signal.HOLD
        if cur_side is not None:
            ctx.close_position(self.PRIMARY)

        price = candle.close
        equity = ctx.account.equity
        if price is None or price <= 0 or equity <= 0:
            return Signal.HOLD
        notional = self.gross_frac * equity
        ctx.market_order(self.PRIMARY, want, notional / price)
        return Signal.HOLD
