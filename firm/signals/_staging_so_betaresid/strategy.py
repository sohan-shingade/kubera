"""SOL-vs-BTC short-horizon beta-residual continuation (momentum on residual).

Hypothesis: SOL-PERP carries a structurally high (and slow-moving) beta to
BTC-PERP. When the cumulative residual r_sol_t - beta * r_btc_t over a
recent K-hour window prints an extreme value (|z| > 2 over a ~20d
distribution), it reflects an idiosyncratic SOL flow event in progress —
validator/congestion news, large perp positioning push, ecosystem
catalysts — and that flow CONTINUES for the next ~48 hours as
discretionary and CTA books extend exposure into the move (slow-moving
position absorption by directional desks who do not view themselves as
arb counterparties to the dispersion). We trade WITH the residual: long
SOL when residual is significantly positive, short when significantly
negative. Hyperliquid execution; SOL-only leg (the hedged-residual is the
signal, not the position).
"""
from typing import List, Optional

import numpy as np
from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolBtcBetaResidualMomentum(Strategy):
    """Trade SOL-PERP momentum on the residual of a rolling beta to BTC-PERP."""

    def __init__(
        self,
        beta_lookback: int = 168,    # 1 week of hourly bars for rolling beta
        residual_window: int = 24,   # cumulate residual over last 24h
        sigma_window: int = 480,     # ~20d for adaptive z-threshold
        z_threshold: float = 2.0,    # entry: |z| > 2 sigma
        hold_hours: int = 48,        # fixed-time exit
        notional_pct: float = 0.5,   # 50% of equity per entry
    ):
        self.beta_lookback = int(beta_lookback)
        self.residual_window = int(residual_window)
        self.sigma_window = int(sigma_window)
        self.z_threshold = float(z_threshold)
        self.hold_hours = int(hold_hours)
        self.notional_pct = float(notional_pct)
        # State (re-init in reset())
        self._sol_prev_close: Optional[float] = None
        self._btc_prev_close: Optional[float] = None
        self._r_sol: List[float] = []
        self._r_btc: List[float] = []
        self._resid_sums: List[float] = []
        self._open_bars: int = 0  # bars since current entry; 0 = flat

    @property
    def name(self) -> str:
        return (
            f"SolBtcBetaResidMom("
            f"beta{self.beta_lookback},sum{self.residual_window},"
            f"sig{self.sigma_window},z{self.z_threshold},h{self.hold_hours})"
        )

    def reset(self) -> None:
        self._sol_prev_close = None
        self._btc_prev_close = None
        self._r_sol = []
        self._r_btc = []
        self._resid_sums = []
        self._open_bars = 0

    def _has_open_position(self, ctx) -> bool:
        for p in ctx.positions:
            if p.market == "SOL-PERP" and abs(p.size) > 1e-12:
                return True
        return False

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        btc_hist = ctx.get_candles("BTC-PERP", lookback=2)
        if not btc_hist:
            return Signal.HOLD
        btc_close_now = btc_hist[-1].close
        sol_close_now = candle.close

        if self._sol_prev_close is None or self._btc_prev_close is None:
            self._sol_prev_close = sol_close_now
            self._btc_prev_close = btc_close_now
            return Signal.HOLD

        if self._sol_prev_close <= 0 or self._btc_prev_close <= 0:
            self._sol_prev_close = sol_close_now
            self._btc_prev_close = btc_close_now
            return Signal.HOLD
        r_sol = float(np.log(sol_close_now / self._sol_prev_close))
        r_btc = float(np.log(btc_close_now / self._btc_prev_close))
        self._sol_prev_close = sol_close_now
        self._btc_prev_close = btc_close_now

        self._r_sol.append(r_sol)
        self._r_btc.append(r_btc)
        if len(self._r_sol) > self.beta_lookback:
            self._r_sol = self._r_sol[-self.beta_lookback:]
            self._r_btc = self._r_btc[-self.beta_lookback:]

        # Manage existing position FIRST: timed exit.
        if self._has_open_position(ctx):
            self._open_bars += 1
            if self._open_bars >= self.hold_hours:
                ctx.close_position("SOL-PERP")
                self._open_bars = 0
            return Signal.HOLD
        else:
            self._open_bars = 0

        if len(self._r_sol) < self.beta_lookback:
            return Signal.HOLD

        rs = np.asarray(self._r_sol, dtype=float)
        rb = np.asarray(self._r_btc, dtype=float)
        var_b = float(np.var(rb))
        if var_b < 1e-12:
            return Signal.HOLD
        cov_sb = float(np.cov(rs, rb, ddof=0)[0, 1])
        beta = cov_sb / var_b

        k = min(self.residual_window, len(rs))
        recent_rs = rs[-k:]
        recent_rb = rb[-k:]
        cum_resid = float(np.sum(recent_rs - beta * recent_rb))

        self._resid_sums.append(cum_resid)
        if len(self._resid_sums) > self.sigma_window:
            self._resid_sums = self._resid_sums[-self.sigma_window:]

        if len(self._resid_sums) < max(60, self.residual_window * 2):
            return Signal.HOLD

        sig_arr = np.asarray(self._resid_sums, dtype=float)
        sigma_S = float(np.std(sig_arr))
        if sigma_S < 1e-9:
            return Signal.HOLD
        z = cum_resid / sigma_S

        if abs(z) < self.z_threshold:
            return Signal.HOLD

        equity = float(getattr(ctx.account, "equity", 0.0))
        if equity <= 0:
            return Signal.HOLD
        notional = self.notional_pct * equity
        size_units = notional / max(sol_close_now, 1e-9)
        if size_units <= 0:
            return Signal.HOLD

        # Momentum/continuation: positive residual -> SOL outperforming
        # BTC-beta -> long SOL; negative -> short SOL.
        if z > 0:
            ctx.market_order("SOL-PERP", Side.LONG, size_units, venue="hyperliquid")
        else:
            ctx.market_order("SOL-PERP", Side.SHORT, size_units, venue="hyperliquid")
        self._open_bars = 0
        return Signal.HOLD
