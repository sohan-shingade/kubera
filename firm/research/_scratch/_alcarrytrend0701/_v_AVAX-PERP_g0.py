"""CarryGatedTrend — 2-week alt-PERP momentum, held only on the funding-collecting side.

A slow 336h (2-week) log-momentum on a single liquid alt perp, but the position is
taken ONLY when the trend direction is ALSO the side that collects Hyperliquid
funding: go LONG the up-trend only when trailing funding < -thr (shorts pay longs),
go SHORT the down-trend only when trailing funding > +thr (longs pay shorts). When
trend and carry disagree (the crowded case — chasing momentum while paying the
funding tax), stay FLAT.

Mechanism: leveraged momentum chasers on Hyperliquid crowd the trending side and
PAY funding to hold it. Naive alt TSMOM therefore pays the funding tax on the
crowded side and eats the mean-reverting unwind when that crowd flips. Taking the
trend ONLY when funding pays you (crowd is offside) collects carry AND rides an
under-owned trend that is less prone to a violent funding-driven unwind. Basis-arb
desks warehouse the delta-neutral inventory that sets funding but don't take the
directional trend, so the carry-favorable trend leg is left to a smaller cohort ->
capacity/warehousing constraint, not a free lunch.

All statistics trailing-only: 336h realized log-return for the trend sign and a
trailing gate_window mean of hourly funding for the carry gate. No full-sample
normalization, no look-ahead. State transitions are on trailing quantities ->
deterministic fills -> reproduces bit-for-bit on the bridge.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class CarryGatedTrend(Strategy):
    """336h alt-PERP trend, held only on the Hyperliquid-funding-collecting side."""

    MARKET = "AVAX-PERP"

    def __init__(
        self,
        mom_h: int = 336,           # trend lookback (hours) = 2 weeks
        gate_window_h: int = 168,   # trailing funding-mean window (hours) = 1 week
        funding_thr: float = 0.0,   # carry-gate band on trailing mean hourly funding
        gate_on: bool = False,       # False -> plain TSMOM ablation (gate removed)
        position_size_pct: float = 0.20,
    ):
        self.mom_h = mom_h
        self.gate_window_h = gate_window_h
        self.funding_thr = funding_thr
        self.gate_on = gate_on
        self.position_size_pct = position_size_pct
        self._current_side: Optional[Side] = None
        self._last_eval_ts: Optional[int] = None

    @property
    def name(self) -> str:
        g = "on" if self.gate_on else "off"
        return (
            f"CarryGatedTrend({self.MARKET},mom{self.mom_h}h,"
            f"gw{self.gate_window_h}h,thr{self.funding_thr:g},gate={g})"
        )

    def reset(self) -> None:
        self._current_side = None
        self._last_eval_ts = None

    def _trailing_funding_mean(self, ctx) -> Optional[float]:
        raw = ctx.get_funding_rates(self.MARKET, lookback=self.gate_window_h * 4)
        if not raw:
            return None
        seen: set = set()
        rates: list = []
        for tup in raw:
            if not tup or len(tup) < 2:
                continue
            rts = int(tup[0])
            if rts in seen:
                continue
            seen.add(rts)
            rates.append(float(tup[1]))
        if len(rates) < self.gate_window_h:
            return None
        window = rates[-self.gate_window_h:]
        return sum(window) / float(len(window))

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None or candle.market != self.MARKET:
            return Signal.HOLD

        ts = int(candle.ts)
        # Bridge dedupe guard (funding snapshot query does not filter venue).
        if self._last_eval_ts is not None and ts == self._last_eval_ts:
            return Signal.HOLD
        self._last_eval_ts = ts

        # Need mom_h+1 clean price bars. history[-1] is the current candle.
        if history is None or len(history) < self.mom_h + 1:
            return Signal.HOLD
        p_now = float(history[-1].close)
        p_past = float(history[-1 - self.mom_h].close)
        if p_now <= 0.0 or p_past <= 0.0:
            return Signal.HOLD
        mom = (p_now / p_past) - 1.0   # 336h simple return; sign is all we use

        # Trend side.
        if mom > 0.0:
            trend_side: Optional[Side] = Side.LONG
        elif mom < 0.0:
            trend_side = Side.SHORT
        else:
            trend_side = None

        # Carry gate: only keep the trend side if funding pays that side.
        target_side = trend_side
        if self.gate_on and trend_side is not None:
            fmean = self._trailing_funding_mean(ctx)
            if fmean is None:
                return Signal.HOLD
            # funding>0: longs pay shorts -> SHORT collects. funding<0: LONG collects.
            long_collects = fmean < -self.funding_thr
            short_collects = fmean > self.funding_thr
            if trend_side == Side.LONG and not long_collects:
                target_side = None
            elif trend_side == Side.SHORT and not short_collects:
                target_side = None

        # Reconcile position to target_side.
        if self._current_side is not None and self._current_side != target_side:
            ctx.close_position(self.MARKET)
            self._current_side = None

        if target_side is not None and self._current_side is None:
            close = float(candle.close)
            if close <= 0.0:
                return Signal.HOLD
            equity = getattr(getattr(ctx, "account", None), "equity", None)
            if equity is None or equity <= 0:
                equity = 10_000.0
            size = (float(equity) * self.position_size_pct) / close
            if size <= 0:
                return Signal.HOLD
            ctx.market_order(self.MARKET, target_side, size)
            self._current_side = target_side

        return Signal.HOLD
