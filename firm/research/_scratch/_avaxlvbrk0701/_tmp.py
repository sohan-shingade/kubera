"""AVAX low-vol-compression breakout continuation (vol-targeted).

Transfer of the desk's booked low-vol-breakout family (ETH, SUI) to a 3rd,
independent market. The edge is NOT the trend sign -- raw AVAX time-series
momentum is mediocre and regime-dependent. The alpha is the GATE: we take a
channel breakout ONLY when it fires out of a *compressed* realized-vol regime
(current 168h realized vol sitting in the bottom 30% of its trailing 30-day
distribution).

Mechanism (named friction, named participants): volatility clusters, and the
transition from a low-vol coil to expansion is paced by hedging flow. Through a
quiet range, perp market-makers and LPs accumulate short gamma -- they have been
fading both edges of a tight range and collecting theta. When price genuinely
breaks the prior 48h channel, those dealers must hedge in the direction of the
move to stay flat: buying the breakout up, selling the breakout down. AVAX is a
market that *trends through extensions* -- this desk's overreaction/thrust-fade
reversion strategies were repeatedly found dead on AVAX because price continues
rather than mean-reverts after a stretch. That same property is what a gated
breakout monetises: once compression breaks, the move persists. The fade side is
limit-to-arbitrage -- AVAX spot borrow is thin and carrying the opposite perp leg
means paying wide funding -- so continuation runs for roughly two days before
absorption. We ride it for H=48h, sized by inverse realized vol to a constant
daily risk target so risk is held constant across vol regimes and the drawdown
stays well inside the 20% rail.

Long AND short -- both legs contribute (this is not AVAX-bull beta; deployment is
~1/3 of bars, only while a fresh compressed-regime break is live). Because it is
episodic and gated on a different underlying, its return stream is expected to be
only weakly correlated to the ETH and SUI cells of the same mechanism, so it adds
breadth rather than duplicating the trend book.

Causality: the firm bridge appends the current candle to `history` BEFORE
calling on_candle, so `history[-1]` IS the current bar. The prior-w-bar channel
must therefore EXCLUDE the current candle: `history[-(w+1):-1]`. The breakout
test compares that channel against the just-closed `candle.close`; the position
is held into subsequent bars, so there is no look-ahead. Deterministic,
price-only -> expected bit-identical on re-run.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AvaxLowVolBreakoutCont(Strategy):
    """AVAX-PERP breakout continuation, gated on a compressed realized-vol regime."""

    EXEC_MARKET = "AVAX-PERP"

    def __init__(
        self,
        breakout_w: int = 120,          # channel lookback (hours) for the high/low break
        rv_window: int = 168,          # realized-vol window (hours, ~1 week)
        ref_window: int = 720,         # trailing window (hours, ~30d) for the vol percentile
        comp_pctl: float = 30.0,       # "compressed" = rv in bottom 30% of ref_window
        hold_h: int = 48,              # ride the continuation for ~2 days
        target_daily_vol: float = 0.010,
        max_frac: float = 1.0,
    ):
        self.breakout_w = breakout_w
        self.rv_window = rv_window
        self.ref_window = ref_window
        self.comp_pctl = comp_pctl
        self.hold_h = hold_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._rv_hist: List[float] = []   # trailing realized-vol values (one per bar)
        self._hold: int = 0
        self._target: float = 0.0
        self._cur_frac: float = 0.0

    @property
    def name(self) -> str:
        return (
            f"AvaxLowVolBreakoutCont(w{self.breakout_w}h,rv{self.rv_window}h,"
            f"ref{self.ref_window}h,p{self.comp_pctl:.0f},H{self.hold_h}h,"
            f"tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._rv_hist = []
        self._hold = 0
        self._target = 0.0
        self._cur_frac = 0.0

    @staticmethod
    def _std(xs: List[float]) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        m = sum(xs) / n
        return (sum((x - m) ** 2 for x in xs) / n) ** 0.5

    @staticmethod
    def _percentile(xs: List[float], p: float) -> float:
        # linear-interp percentile on a sorted copy (deterministic).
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

        # history INCLUDES the current candle (history[-1] is `candle`).
        # Need: w+1 bars for the prior-w channel (excl. current) + rv_window+1 closes.
        need = max(self.breakout_w + 1, self.rv_window + 1)
        if len(history) < need:
            return Signal.HOLD

        closes = [c.close for c in history]   # closes[-1] == candle.close
        # realized vol of last rv_window hourly log returns, causal (incl. current).
        sub = closes[-(self.rv_window + 1):]
        rets = []
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        rv = self._std(rets)
        if rv > 0.0:
            self._rv_hist.append(rv)
            if len(self._rv_hist) > self.ref_window:
                self._rv_hist = self._rv_hist[-self.ref_window:]

        # If we are mid-continuation, keep holding and count down.
        if self._hold > 0:
            self._hold -= 1
            self._rebalance_to(self._target, candle.close, ctx)
            if self._hold == 0:
                self._target = 0.0
                self._rebalance_to(0.0, candle.close, ctx)
            return Signal.HOLD

        # Need a full reference distribution before the gate is meaningful.
        if len(self._rv_hist) < self.ref_window or rv <= 0.0:
            return Signal.HOLD

        thr = self._percentile(self._rv_hist, self.comp_pctl)
        if rv > thr:   # not compressed
            return Signal.HOLD

        # Prior breakout_w-bar channel EXCLUDES the current candle.
        window = history[-(self.breakout_w + 1):-1]
        chan_hi = max(c.high for c in window)
        chan_lo = min(c.low for c in window)
        px = candle.close

        sign = 0.0
        if px > chan_hi:
            sign = 1.0
        elif px < chan_lo:
            sign = -1.0
        if sign == 0.0:
            return Signal.HOLD

        size_frac = min(self.max_frac, self.target_daily_vol / (rv * math.sqrt(24.0)))
        self._target = sign * size_frac
        self._hold = self.hold_h
        self._rebalance_to(self._target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac
        eq = ctx.account.equity
        if eq <= 0:
            return
        # Flip (or pass through flat): flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.EXEC_MARKET)
            self._cur_frac = 0.0
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._cur_frac = target
