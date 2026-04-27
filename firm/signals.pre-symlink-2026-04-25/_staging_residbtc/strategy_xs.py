"""SolBtcEthCarryRotate — daily cross-sectional funding-carry rotation across SOL/BTC/ETH.

Hypothesis: rank SOL-PERP, BTC-PERP, ETH-PERP by their trailing N-hour
mean Hyperliquid funding rate. Go LONG the lowest-funding (carry-receiver)
market and SHORT the highest-funding (carry-payer) market every M bars.
Hold to next rebalance. The middle market stays flat.
"""
from __future__ import annotations
import math
from typing import Optional
import numpy as np
from flint.strategy.base import Strategy
from flint.models import Signal, Side


class SolBtcEthCarryRotate(Strategy):
    MARKETS = ("SOL-PERP", "BTC-PERP", "ETH-PERP")

    def __init__(self, fund_lb=24, hold=24, position_frac=0.4):
        self.fund_lb = int(fund_lb)
        self.hold = int(hold)
        self.position_frac = float(position_frac)
        self.bar_count = 0
        self.last_rebal_bar = -10**9
        self.long_market: Optional[str] = None
        self.short_market: Optional[str] = None

    @property
    def name(self):
        return f"SolBtcEthCarryRotate(flb={self.fund_lb},h={self.hold})"

    def reset(self):
        self.bar_count = 0
        self.last_rebal_bar = -10**9
        self.long_market = None
        self.short_market = None

    def _safe_order(self, ctx, market, side, size, tag):
        try:
            ctx.market_order(market, side, size, tag=tag)
            return True
        except Exception:
            return False

    def _safe_close(self, ctx, market):
        try:
            ctx.close_position(market)
        except Exception:
            pass

    def on_candle(self, candle, history, ctx=None):
        self.bar_count += 1
        if ctx is None:
            return Signal.HOLD
        if self.bar_count - self.last_rebal_bar < self.hold:
            return Signal.HOLD

        means: dict = {}
        for m in self.MARKETS:
            try:
                fr = ctx.get_funding_rates(m, lookback=self.fund_lb)
            except Exception:
                fr = None
            if not fr or len(fr) < self.fund_lb:
                return Signal.HOLD
            rates = np.asarray([float(r[1]) for r in fr], dtype=float)
            if not np.isfinite(rates).all():
                return Signal.HOLD
            means[m] = float(np.mean(rates))

        ranked = sorted(means.items(), key=lambda kv: kv[1])
        new_long = ranked[0][0]
        new_short = ranked[-1][0]

        if self.long_market is not None and self.long_market != new_long:
            self._safe_close(ctx, self.long_market)
            self.long_market = None
        if self.short_market is not None and self.short_market != new_short:
            self._safe_close(ctx, self.short_market)
            self.short_market = None

        try:
            equity = float(ctx.account.equity)
        except Exception:
            return Signal.HOLD
        if equity <= 0 or not math.isfinite(equity):
            return Signal.HOLD

        if self.long_market != new_long:
            cs = ctx.get_candles(new_long, lookback=2)
            if cs:
                price = float(cs[-1].close)
                if price > 0:
                    size = (equity * self.position_frac) / price
                    if size > 0 and self._safe_order(ctx, new_long, Side.LONG, size, "xs_long"):
                        self.long_market = new_long

        if self.short_market != new_short:
            cs = ctx.get_candles(new_short, lookback=2)
            if cs:
                price = float(cs[-1].close)
                if price > 0:
                    size = (equity * self.position_frac) / price
                    if size > 0 and self._safe_order(ctx, new_short, Side.SHORT, size, "xs_short"):
                        self.short_market = new_short

        self.last_rebal_bar = self.bar_count
        return Signal.HOLD
