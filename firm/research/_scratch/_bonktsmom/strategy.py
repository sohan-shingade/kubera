"""Volatility-scaled 2-week time-series momentum on BONK-PERP (Hyperliquid).

Hypothesis: BONK-PERP is a small-cap, retail-flow-dominated Solana memecoin
perpetual. The basis/arb desks that grind multi-week trend out of BTC/ETH are
capacity-constrained here -- the spot float is thin, costly to borrow, and
carrying a short means paying wide perp funding -- so directional moves
underreact and persist over a ~2-week (336h) horizon before being absorbed.
We take the sign of the trailing 336h log return (long uptrends, short
downtrends) and size the position inversely to trailing realized volatility at
a low constant risk target. The volatility target is load-bearing: it de-levers
into BONK's frequent vol spikes (where forward Sharpe collapses and drawdowns
cluster), holding the full-window drawdown inside the 20% rail while a raw
+/-sign trend would breach it badly. A no-trade band on target leverage keeps
turnover in the honest 20-500x/yr range. Deterministic, price-only logic
(funding affects PnL but not the decision), so re-runs are bit-identical.
"""

from typing import List, Optional
import math
import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BonkVolScaledTSMOM(Strategy):
    """Long/short 2-week TSMOM on BONK-PERP, inverse-vol sized to a low risk target."""

    def __init__(
        self,
        market: str = "BONK-PERP",
        lookback: int = 336,       # trailing-return horizon (hours, ~2 weeks)
        vol_window: int = 168,     # realized-vol estimation window (hours)
        target_vol: float = 0.13,  # annualized vol target (low -> dd inside 20% rail)
        lev_cap: float = 2.0,      # max gross leverage (non-binding for BONK)
        band: float = 0.025,       # no-trade band on target leverage
    ):
        self.market = market
        self.lookback = lookback
        self.vol_window = vol_window
        self.target_vol = target_vol
        self.lev_cap = lev_cap
        self.band = band
        self._cur_lev = 0.0
        self._hours_per_year = 365.25 * 24.0

    @property
    def name(self) -> str:
        return f"BonkVolScaledTSMOM({self.lookback}h,tv{self.target_vol},cap{self.lev_cap})"

    def reset(self) -> None:
        self._cur_lev = 0.0

    def _signed_exposure_units(self, ctx) -> float:
        """Net signed position size in contracts for this market."""
        units = 0.0
        for p in ctx.positions:
            if p.market != self.market:
                continue
            units += p.size if p.side == Side.LONG else -p.size
        return units

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        warmup = max(self.lookback, self.vol_window) + 1
        if ctx is None or len(history) < warmup:
            return Signal.HOLD

        # history[-1] IS the current candle (Flint convention).
        closes = np.array([c.close for c in history[-(self.lookback + 1):]], dtype=float)
        if closes[0] <= 0.0 or closes[-1] <= 0.0:
            return Signal.HOLD

        # Trailing N-hour log return (known at this bar's close).
        trail = math.log(closes[-1] / closes[0])

        # Realized vol from the last vol_window hourly log returns.
        vc = np.array([c.close for c in history[-(self.vol_window + 1):]], dtype=float)
        logret = np.diff(np.log(vc))
        rv = float(np.std(logret)) * math.sqrt(self._hours_per_year)
        if rv < 1e-9:
            return Signal.HOLD

        sign = 1.0 if trail > 0 else -1.0
        desired_lev = sign * min(self.lev_cap, self.target_vol / rv)

        # No-trade band: only rebalance when target leverage moves materially.
        if abs(desired_lev - self._cur_lev) <= self.band:
            return Signal.HOLD
        self._cur_lev = desired_lev

        equity = float(ctx.account.equity)
        price = float(candle.close)
        if equity <= 0.0 or price <= 0.0:
            return Signal.HOLD

        target_units = desired_lev * equity / price
        cur_units = self._signed_exposure_units(ctx)
        delta = target_units - cur_units
        if abs(delta) * price < 1e-6 * max(equity, 1.0):
            return Signal.HOLD

        if delta > 0:
            ctx.market_order(self.market, Side.LONG, abs(delta))
        else:
            ctx.market_order(self.market, Side.SHORT, abs(delta))
        return Signal.HOLD
