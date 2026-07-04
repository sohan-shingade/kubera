"""Idiosyncratic residual continuation: alt-PERP vs BTC factor.

Strip BTC beta from the alt's returns (rolling OLS beta over BETA_WIN), accumulate
the idiosyncratic residual return over SIG_WIN, and ride its sign: when the alt has
been strong AFTER removing BTC moves, that alt-specific strength continues
short-term. Single-leg alt position; BTC is a data factor read cross-market."""

from collections import deque
from typing import List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltResidualContinuation(Strategy):
    """Beta-neutral residual momentum on a single alt vs BTC."""

    def __init__(self, beta_win: int = 168, sig_win: int = 72,
                 entry: float = 0.5, exit: float = 0.0,
                 btc_market: str = "BTC-PERP", capital_frac: float = 0.95):
        self.beta_win = beta_win
        self.sig_win = sig_win
        self.entry = entry          # residual-cumret threshold to flip on
        self.exit = exit            # |cum| below this -> flat
        self.btc_market = btc_market
        self.capital_frac = capital_frac
        self._alt: deque = deque(maxlen=beta_win + 2)
        self._btc: deque = deque(maxlen=beta_win + 2)
        self._res: deque = deque(maxlen=sig_win)
        self._target = 0

    @property
    def name(self) -> str:
        return f"AltResidualContinuation(b{self.beta_win}h,s{self.sig_win}h,e{self.entry})"

    def reset(self) -> None:
        self._alt = deque(maxlen=self.beta_win + 2)
        self._btc = deque(maxlen=self.beta_win + 2)
        self._res = deque(maxlen=self.sig_win)
        self._target = 0

    def on_candle(self, candle: Candle, history: List[Candle],
                  ctx: Optional[object] = None) -> Signal:
        if ctx is None:
            return Signal.HOLD
        bars = ctx.get_candles(self.btc_market, lookback=1)
        if not bars:
            return Signal.HOLD
        btc = float(bars[-1].close)
        if btc <= 0 or candle.close <= 0:
            return Signal.HOLD

        self._alt.append(float(candle.close))
        self._btc.append(btc)
        if len(self._alt) < self.beta_win + 2:
            return Signal.HOLD

        a = np.asarray(self._alt, dtype=float)
        b = np.asarray(self._btc, dtype=float)
        ra = np.diff(np.log(a))
        rb = np.diff(np.log(b))
        # rolling OLS beta over the last beta_win returns
        ra_w, rb_w = ra[-self.beta_win:], rb[-self.beta_win:]
        var_b = float(np.var(rb_w))
        if var_b <= 1e-12:
            return Signal.HOLD
        beta = float(np.cov(ra_w, rb_w)[0, 1] / var_b)
        # current-bar residual
        res_t = float(ra[-1] - beta * rb[-1])
        self._res.append(res_t)
        if len(self._res) < self.sig_win:
            return Signal.HOLD

        cum = float(np.sum(self._res))          # idiosyncratic cum-return, sig_win
        sd = float(np.std(self._res)) * np.sqrt(self.sig_win)
        if sd <= 1e-12:
            return Signal.HOLD
        score = cum / sd                        # standardized residual momentum

        prev = self._target
        if score >= self.entry:
            self._target = 1
        elif score <= -self.entry:
            self._target = -1
        if abs(score) <= self.exit:
            self._target = 0

        if self._target == prev:
            return Signal.HOLD

        for pos in ctx.positions:
            if pos.market == candle.market:
                ctx.close_position(candle.market)
                break
        if self._target != 0:
            size = (float(ctx.account.equity) * self.capital_frac) / float(candle.close)
            if size > 0:
                side = Side.LONG if self._target == 1 else Side.SHORT
                ctx.market_order(candle.market, side, size)
        return Signal.HOLD
