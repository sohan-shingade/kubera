"""Thin-float alt-basket low-vol-compression breakout continuation (vol-targeted).

Same single-name mechanism that is already live on ETH and SUI, run independently
and simultaneously across a 3-name thin-float alt panel (INJ, WIF, BONK). The
single-name edge is REAL at the gross level on these names (INJ gross OOS ~0.72,
DD -14%) but net-of-fees-and-rf it is marginal because the compressed-regime gate
makes any ONE name episodic — capital sits flat most of the time, so the rf=5%
hurdle is paid against a tiny annualized vol. Running the SAME gate on three
weakly-correlated names raises the fraction of bars with capital deployed (the
union of three episodic streams) and diversifies the per-trade noise, so the
portfolio carries the same gross edge against a less rf-punished, lower-vol
return stream. This is portfolio construction, not signal tuning: per-name gate
params are frozen at the SUI-live values; the only basket choices are the
membership (the positive-net subset of a pre-registered 4-name screen) and
equal inverse-vol risk weighting capped so aggregate gross <= 1.0.

Mechanism (named friction / participants): vol clusters; the coil->expansion
transition is paced by perp dealers unwinding short gamma accumulated while
fading a tight range. On thin-float perps (INJ staked/locked, WIF & BONK
memecoin floats concentrated and expensive/thin to borrow) the fade side is
limits-to-arbitrage: opposite-side desks cannot size cheaply, so a break out of
compression continues ~2 days before absorption. Capacity-constrained, hence
persistent.

Causality: the bridge appends the current candle to history before on_candle, and
ctx.get_candles(m) likewise returns history through the current bar, so the
prior-w channel EXCLUDES the current bar (window = candles[-(w+1):-1]) and the
breakout test compares it against the just-closed price. Held into later bars ->
no look-ahead. Deterministic, price-only -> bit-identical on re-run.
"""

from typing import Dict, List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltThinFloatLowVolBreakoutBasket(Strategy):
    """Per-name low-vol-compression breakout continuation across a thin-float alt panel."""

    MARKETS = ["INJ-PERP", "WIF-PERP", "BONK-PERP"]

    def __init__(
        self,
        breakout_w: int = 48,
        rv_window: int = 168,
        ref_window: int = 720,
        comp_pctl: float = 30.0,
        hold_h: int = 48,
        target_daily_vol: float = 0.010,
        max_frac: float = 1.0 / 3.0,   # per-name cap -> aggregate gross <= 1.0
    ):
        self.breakout_w = breakout_w
        self.rv_window = rv_window
        self.ref_window = ref_window
        self.comp_pctl = comp_pctl
        self.hold_h = hold_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._rv_hist: Dict[str, List[float]] = {}
        self._hold: Dict[str, int] = {}
        self._target: Dict[str, float] = {}
        self._cur_frac: Dict[str, float] = {}
        self.reset()

    @property
    def name(self) -> str:
        return (
            f"AltThinFloatLowVolBreakoutBasket("
            f"INJ.WIF.BONK,w{self.breakout_w}h,rv{self.rv_window}h,"
            f"p{self.comp_pctl:.0f},H{self.hold_h}h,tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._rv_hist = {m: [] for m in self.MARKETS}
        self._hold = {m: 0 for m in self.MARKETS}
        self._target = {m: 0.0 for m in self.MARKETS}
        self._cur_frac = {m: 0.0 for m in self.MARKETS}

    @staticmethod
    def _std(xs: List[float]) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        m = sum(xs) / n
        return (sum((x - m) ** 2 for x in xs) / n) ** 0.5

    @staticmethod
    def _percentile(xs: List[float], p: float) -> float:
        s = sorted(xs)
        if not s:
            return 0.0
        if len(s) == 1:
            return s[0]
        rank = (p / 100.0) * (len(s) - 1)
        lo = int(math.floor(rank))
        hi = int(math.ceil(rank))
        if lo == hi:
            return s[lo]
        return s[lo] + (s[hi] - s[lo]) * (rank - lo)

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = max(self.breakout_w + 1, self.rv_window + 1, self.ref_window + 2)
        for m in self.MARKETS:
            cs = ctx.get_candles(m, lookback=need + self.ref_window + 5)
            if not cs or len(cs) < need:
                continue
            self._step_market(m, cs, ctx)
        return Signal.HOLD

    def _step_market(self, m: str, cs: List[Candle], ctx) -> None:
        closes = [c.close for c in cs]   # closes[-1] == current bar
        sub = closes[-(self.rv_window + 1):]
        rets = []
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        rv = self._std(rets)
        if rv > 0.0:
            hist = self._rv_hist[m]
            hist.append(rv)
            if len(hist) > self.ref_window:
                self._rv_hist[m] = hist[-self.ref_window:]

        px = cs[-1].close

        # Mid-continuation: keep holding, count down.
        if self._hold[m] > 0:
            self._hold[m] -= 1
            self._rebalance_to(m, self._target[m], px, ctx)
            if self._hold[m] == 0:
                self._target[m] = 0.0
                self._rebalance_to(m, 0.0, px, ctx)
            return

        if len(self._rv_hist[m]) < self.ref_window or rv <= 0.0:
            return
        thr = self._percentile(self._rv_hist[m], self.comp_pctl)
        if rv > thr:   # not compressed
            return

        window = cs[-(self.breakout_w + 1):-1]   # prior channel, excl current bar
        chan_hi = max(c.high for c in window)
        chan_lo = min(c.low for c in window)
        sign = 0.0
        if px > chan_hi:
            sign = 1.0
        elif px < chan_lo:
            sign = -1.0
        if sign == 0.0:
            return

        size_frac = min(self.max_frac, self.target_daily_vol / (rv * math.sqrt(24.0)))
        self._target[m] = sign * size_frac
        self._hold[m] = self.hold_h
        self._rebalance_to(m, self._target[m], px, ctx)

    def _rebalance_to(self, m: str, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac[m]
        eq = ctx.account.equity
        if eq <= 0:
            return
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(m)
            self._cur_frac[m] = 0.0
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(m, side, size)
        self._cur_frac[m] = target
