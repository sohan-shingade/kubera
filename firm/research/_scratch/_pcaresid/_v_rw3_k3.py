"""Dollar-neutral alt-panel cross-sectional residual reversion.

Within a 16-name alt-perp panel, decompose each name's daily return into a
common-factor component (loading on the equal-weight panel factor) plus an
idiosyncratic residual. The SHORT-horizon cumulative residual mean-reverts:
names that have idiosyncratically OUT-performed the panel over the last few
days give back the excess; names that have idiosyncratically UNDER-performed
recover. Long the most-negative-residual names, short the most-positive,
equal-dollar, weekly rebalance.

Mechanism (named participants / frictions):
  * The common factor is crypto-beta (BTC-led risk-on/off). What's left after
    projecting it out is name-specific flow: a single-name liquidation cascade,
    a token-unlock dump, a listing/airdrop pump, a perp-funding squeeze on ONE
    alt. These are inventory shocks absorbed by a thin set of alt-perp market
    makers (Wintermute, GSR, Amber) whose risk limits cap how much single-name
    idiosyncratic inventory they hold. They re-mark toward fair value over
    several days as the shock-flow clears -> the residual reverts.
  * Beta is estimated over a 60-day trailing window (slow, stable loadings);
    the reversion is read off the most-recent `resid_window`-day cumulative
    residual (fast). Separating the estimation horizon from the signal horizon
    is what makes this short-term reversal rather than factor momentum.
  * Weekly rebalance + keep-matching-leg hysteresis -> low turnover (~3-6x/yr)
    and deterministic fills under hourly re-runs (slow risk-style ranks
    reproduce on the bridge where fast directional ranks do not).

Why it persists (capacity + behavioural):
  * Capacity: alt-perp single-name MM inventory limits are small relative to a
    cascade/unlock shock, so a multi-day clearing window is structural. A
    dollar-neutral book at low gross sits inside that band.
  * Behavioural: retail momentum-chases the idiosyncratic move (FOMO into the
    pumping alt, panic out of the dumping one), overshooting fair value and
    handing the reversion premium to the patient market-neutral book.

Funding is a material share of the pnl (the short leg collects funding on the
crowded-long names); backtests run include_funding=True. Execution is
dollar-neutral on Hyperliquid (universe.venues = [hyperliquid]).
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltResidualReversion(Strategy):
    """Long bottom-K / short top-K alt perps by recent idiosyncratic residual."""

    MARKETS = [
        "ARB-PERP", "AVAX-PERP", "BNB-PERP", "BONK-PERP", "DOGE-PERP",
        "INJ-PERP", "JUP-PERP", "LINK-PERP", "OP-PERP", "PYTH-PERP",
        "RENDER-PERP", "SEI-PERP", "SUI-PERP", "TIA-PERP", "WIF-PERP", "XRP-PERP",
    ]

    MIN_NAMES = 8

    def __init__(
        self,
        beta_window_days: int = 60,
        resid_window_days: int = 3,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.beta_window_days = int(beta_window_days)
        self.resid_window_days = int(resid_window_days)
        self.rebalance_hours = int(rebalance_hours)
        self.n_legs = int(n_legs)
        self.gross_frac = float(gross_frac)
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltResidualReversion(bw{self.beta_window_days}d,"
            f"rw{self.resid_window_days}d,rb{self.rebalance_hours}h,"
            f"K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _resid_scores(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """For each name with full coverage on the trailing calendar-day grid,
        regress its daily returns on the equal-weight panel factor (beta over
        the full window) and return the SUM of residuals over the last
        resid_window_days days. None if breadth < MIN_NAMES."""
        need_days = self.beta_window_days + 1  # closes -> returns
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        names: List[str] = []
        closes: List[List[float]] = []
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if any(d not in dc for d in grid):
                continue
            row = [dc[d] for d in grid]
            if any(p <= 0 for p in row):
                continue
            names.append(m)
            closes.append(row)

        if len(names) < self.MIN_NAMES:
            return None

        rets = np.diff(np.log(np.array(closes, dtype=float)), axis=1)  # N x T
        factor = rets.mean(axis=0)  # equal-weight panel factor (1-factor PCA proxy)
        f_c = factor - factor.mean()
        var_f = float(np.dot(f_c, f_c))
        if var_f <= 0.0:
            return None

        rw = min(self.resid_window_days, rets.shape[1])
        scores: Dict[str, float] = {}
        for i, m in enumerate(names):
            r = rets[i]
            r_c = r - r.mean()
            beta = float(np.dot(r_c, f_c) / var_f)
            resid = r - beta * factor  # idiosyncratic daily residual
            scores[m] = float(np.sum(resid[-rw:]))  # recent cumulative residual
        return scores

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        if (
            self._last_rebalance_ts is not None
            and ts - self._last_rebalance_ts < self.rebalance_hours * 3600
        ):
            return Signal.HOLD

        scores = self._resid_scores(ctx, current_day=ts // 86400)
        if scores is None:
            return Signal.HOLD

        ranked = sorted(scores, key=scores.get)  # ascending residual
        longs = set(ranked[: self.n_legs])        # most-negative resid -> cheap -> LONG
        shorts = set(ranked[-self.n_legs :])      # most-positive resid -> rich -> SHORT

        target_side = {}
        for m in longs:
            target_side[m] = Side.LONG
        for m in shorts:
            target_side[m] = Side.SHORT

        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        equity = ctx.account.equity
        leg_notional = self.gross_frac * equity / (2 * self.n_legs)
        for m, side in target_side.items():
            if m in held:
                continue
            price = self._latest_price(ctx, m)
            if price is None or price <= 0 or leg_notional <= 0:
                continue
            ctx.market_order(m, side, leg_notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
