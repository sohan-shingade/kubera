"""SOL idiosyncratic residual mean-reversion vs BTC beta (SOL execution)."""
from typing import List, Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolBtcResidualMR(Strategy):
    """Long/short SOL when its BTC-beta residual cum-return z-score is extreme (reverts)."""

    def __init__(self, beta_lb: int = 168, z_lb: int = 168, z_entry: float = 1.5,
                 hold: int = 24, market: str = "SOL-PERP", factor: str = "BTC-PERP"):
        self.beta_lb = beta_lb      # rolling window (hours) to estimate beta
        self.z_lb = z_lb            # window for residual-cumret z-score
        self.z_entry = z_entry
        self.hold = hold            # bars to hold before allowing flip/exit
        self.market = market
        self.factor = factor
        self._bars_in_pos = 0
        self._pos = 0               # -1 short, 0 flat, +1 long

    @property
    def name(self) -> str:
        return f"SolBtcResidualMR(bl{self.beta_lb},zl{self.z_lb},z{self.z_entry},h{self.hold})"

    def reset(self) -> None:
        self._bars_in_pos = 0
        self._pos = 0

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        need = max(self.beta_lb, self.z_lb) + 5
        sol = ctx.get_candles(self.market, lookback=need)
        btc = ctx.get_candles(self.factor, lookback=need)
        if sol is None or btc is None:
            return Signal.HOLD
        if len(sol) < need or len(btc) < need:
            return Signal.HOLD

        sc = np.array([c.close for c in sol], dtype=float)
        bc = np.array([c.close for c in btc], dtype=float)
        n = min(len(sc), len(bc))
        sc, bc = sc[-n:], bc[-n:]
        rs = np.diff(sc) / sc[:-1]
        rb = np.diff(bc) / bc[:-1]
        if len(rs) < self.beta_lb + self.z_lb:
            return Signal.HOLD

        # rolling beta over the most recent beta_lb returns
        rb_w = rb[-self.beta_lb:]
        rs_w = rs[-self.beta_lb:]
        vb = np.var(rb_w)
        beta = (np.cov(rs_w, rb_w)[0, 1] / vb) if vb > 0 else 0.0

        # residual returns over the whole z window, then z of trailing cum-residual
        resid = rs - beta * rb
        # cumulative residual over last z_lb, z-scored against its own trailing dist
        cumres = np.cumsum(resid)
        recent = cumres[-self.z_lb:] - cumres[-self.z_lb]
        if len(recent) < 10:
            return Signal.HOLD
        mu = recent[:-1].mean()
        sd = recent[:-1].std()
        if sd <= 0:
            return Signal.HOLD
        z = (recent[-1] - mu) / sd

        # manage hold timer
        if self._pos != 0:
            self._bars_in_pos += 1

        target = 0
        if z >= self.z_entry:
            target = -1   # residual rich -> short SOL (revert down)
        elif z <= -self.z_entry:
            target = 1    # residual cheap -> long SOL (revert up)

        # only act when flat, or hold elapsed and signal changed
        if self._pos == 0:
            if target != 0:
                self._pos = target
                self._bars_in_pos = 0
                size = 0.9
                side = Side.LONG if target == 1 else Side.SHORT
                ctx.market_order(self.market, side, size)
            return Signal.HOLD
        else:
            if self._bars_in_pos >= self.hold and target != self._pos:
                ctx.close_position(self.market)
                self._pos = 0
                self._bars_in_pos = 0
            return Signal.HOLD
