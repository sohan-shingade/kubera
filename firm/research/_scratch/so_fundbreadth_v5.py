"""Alt-funding-breadth contrarian BTC timing.

Breadth of funding across a 9-name Hyperliquid alt-perp panel reads aggregate
retail positioning: broadly positive funding = crowded long leverage =
cascade-de-leveraging risk for BTC (the beta/collateral anchor); broadly
negative funding = short crowding = squeeze fuel. Fade the crowd on BTC-PERP.
BTC's own funding is excluded from the measure because it is dominated by
hedged basis desks, not directional retail.
"""

from collections import deque
from typing import Dict, List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltFundingBreadthBtc(Strategy):
    """Contrarian BTC-PERP timing from alt-panel funding breadth."""

    PANEL = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "LINK-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "WIF-PERP",
        "XRP-PERP",
    ]
    EXEC_MARKET = "BTC-PERP"
    MIN_NAMES = 5          # minimum panel breadth for a valid reading
    Z_WINDOW = 720         # trailing hours for per-name funding z (modes z/alwaysin)
    MIN_HOLD_HOURS = 24

    def __init__(
        self,
        mode: str = "alwaysin",       # 'sign' | 'z' | 'alwaysin'
        smooth_hours: int = 168,  # EMA span for the breadth stat
        threshold: float = 0.5,   # entry threshold on the smoothed stat
        long_only: bool = False,
        gross_frac: float = 1.0,
    ):
        self.mode = mode
        self.smooth_hours = smooth_hours
        self.threshold = threshold
        self.long_only = long_only
        self.gross_frac = gross_frac
        self._rates: Dict[str, deque] = {}
        self._sum: Dict[str, float] = {}
        self._sumsq: Dict[str, float] = {}
        self._last_ts: Dict[str, int] = {}
        self._ema: Optional[float] = None
        self._entry_ts: Optional[int] = None
        self._pos: int = 0

    @property
    def name(self) -> str:
        leg = "L" if self.long_only else "LS"
        return (
            f"AltFundingBreadthBtc({self.mode},S{self.smooth_hours}h,"
            f"t{self.threshold:g},{leg},g{self.gross_frac:.1f})"
        )

    def reset(self) -> None:
        self._rates = {m: deque() for m in self.PANEL}
        self._sum = {m: 0.0 for m in self.PANEL}
        self._sumsq = {m: 0.0 for m in self.PANEL}
        self._last_ts = {}
        self._ema = None
        self._entry_ts = None
        self._pos = 0

    # --- breadth statistic ---

    def _update_rates(self, ctx) -> None:
        for m in self.PANEL:
            recent = ctx.get_funding_rates(m, lookback=1)
            if not recent:
                continue
            ts, rate = recent[-1][0], recent[-1][1]
            if self._last_ts.get(m) == ts:
                continue
            self._last_ts[m] = ts
            r = float(rate)
            dq = self._rates[m]
            dq.append(r)
            self._sum[m] += r
            self._sumsq[m] += r * r
            if len(dq) > self.Z_WINDOW:
                old = dq.popleft()
                self._sum[m] -= old
                self._sumsq[m] -= old * old

    def _raw_stat(self) -> Optional[float]:
        if self.mode == "sign":
            vals = []
            for m in self.PANEL:
                dq = self._rates[m]
                if dq:
                    r = dq[-1]
                    vals.append(1.0 if r > 0 else (-1.0 if r < 0 else 0.0))
            if len(vals) < self.MIN_NAMES:
                return None
            return sum(vals) / len(vals)

        # 'z' and 'alwaysin': per-name funding z vs trailing Z_WINDOW, panel mean
        zs = []
        for m in self.PANEL:
            dq = self._rates[m]
            n = len(dq)
            if n < self.Z_WINDOW // 2:
                continue
            mean = self._sum[m] / n
            var = max(self._sumsq[m] / n - mean * mean, 0.0)
            sd = var ** 0.5
            if sd <= 0:
                continue
            zs.append((dq[-1] - mean) / sd)
        if len(zs) < self.MIN_NAMES:
            return None
        return sum(zs) / len(zs)

    def _smoothed(self, raw: float) -> float:
        alpha = 2.0 / (self.smooth_hours + 1.0)
        self._ema = raw if self._ema is None else alpha * raw + (1 - alpha) * self._ema
        return self._ema

    def _target_pos(self, stat: float) -> int:
        if self.mode == "alwaysin":
            tgt = -1 if stat > 0 else 1
        elif stat > self.threshold:
            tgt = -1
        elif stat < -self.threshold:
            tgt = 1
        else:
            tgt = 0
        if self.long_only and tgt < 0:
            tgt = 0
        return tgt

    # --- main ---

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        if not self._rates:
            self.reset()
        self._update_rates(ctx)

        raw = self._raw_stat()
        if raw is None:
            return Signal.HOLD
        stat = self._smoothed(raw)
        tgt = self._target_pos(stat)

        ts = candle.ts
        if tgt == self._pos:
            return Signal.HOLD
        if (
            self._pos != 0
            and self._entry_ts is not None
            and ts - self._entry_ts < self.MIN_HOLD_HOURS * 3600
        ):
            return Signal.HOLD

        if self._pos != 0:
            ctx.close_position(self.EXEC_MARKET)
            self._pos = 0
            self._entry_ts = None
        if tgt != 0:
            price = candle.close
            if price > 0:
                size = self.gross_frac * ctx.account.equity / price
                if size > 0:
                    side = Side.LONG if tgt > 0 else Side.SHORT
                    ctx.market_order(self.EXEC_MARKET, side, size)
                    self._pos = tgt
                    self._entry_ts = ts
        return Signal.HOLD
