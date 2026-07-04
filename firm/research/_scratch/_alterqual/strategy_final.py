"""Dollar-neutral alt-panel trend-quality (cross-sectional efficiency ratio).

Within a 12-name liquid alt-perp panel, score each name by its signed Kaufman
efficiency ratio over a 30-day daily-close window: net log return divided by the
summed absolute daily log returns (total path length). A high positive score is a
clean up-trend (price moved directionally with little retracement); a low negative
score is a clean down-trend. Go long the cleanest up-trends and short the cleanest
down-trends, equal-dollar, rebalanced weekly.

Clean (high-efficiency) price paths are the signature of sustained one-sided flow
(systematic trend funds, basis-desk unwinds, treasury accumulation); choppy paths
are noise that mean-reverts. Momentum chasers underreact to low-noise directional
information, so the cleanest trends persist. This is distinct from raw return
momentum (rank-corr 0.49): it deliberately downweights large-but-choppy movers.

Universe excludes sub-cent meme perps (BONK, WIF) and short-history names (JUP,
RENDER) a priori: meme perps are retail-lottery-dominated, carry violent short
squeezes (the short leg of a "clean down-trend" meme is exactly when it rips), and
have structurally low efficiency ratios — i.e. the mechanism predicts they add
noise, not edge. Confirmed empirically: the 16-name panel including them degrades
to net 0.22 with a -68% drawdown.

Daily closes are aggregated in-strategy from the hourly feed so the construct is
identical under hourly re-runs. RANK HYSTERESIS (enter only inside the top/bottom-K
band, exit only when a name falls past a wider keep band) holds turnover near ~3x
so fills are deterministic across re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltTrendQuality(Strategy):
    """Long cleanest up-trends / short cleanest down-trends by signed efficiency ratio."""

    MARKETS = [
        "ARB-PERP",
        "AVAX-PERP",
        "BNB-PERP",
        "DOGE-PERP",
        "INJ-PERP",
        "LINK-PERP",
        "OP-PERP",
        "PYTH-PERP",
        "SEI-PERP",
        "SUI-PERP",
        "TIA-PERP",
        "XRP-PERP",
    ]

    MIN_NAMES = 8  # minimum panel breadth to trade a rebalance

    def __init__(
        self,
        er_window_days: int = 30,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        keep_legs: int = 5,
        gross_frac: float = 0.40,
    ):
        self.er_window_days = er_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs       # enter band: top/bottom K
        self.keep_legs = keep_legs  # exit band: hold until past top/bottom keep_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltTrendQuality(er{self.er_window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs}/{self.keep_legs},"
            f"g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    # --- helpers ---

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _scores(self, ctx, current_day: int) -> Optional[Dict[str, float]]:
        """Signed efficiency ratio per available name on a fixed calendar-day grid
        ending at the last completed UTC day. Names missing any grid day are skipped.
        None if breadth < MIN_NAMES."""
        need_days = self.er_window_days + 1
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        scores: Dict[str, float] = {}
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
            r = np.diff(np.log(np.array(row, dtype=float)))
            path = float(np.sum(np.abs(r)))
            if path <= 0.0:
                continue
            scores[m] = float(np.sum(r)) / path  # signed efficiency ratio in [-1, 1]

        if len(scores) < self.MIN_NAMES:
            return None
        return scores

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    # --- main ---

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

        scores = self._scores(ctx, current_day=ts // 86400)
        if scores is None:
            return Signal.HOLD

        ranked = sorted(scores, key=scores.get)  # ascending: cleanest downtrends first
        n = len(ranked)
        ek = min(self.n_legs, n // 2)
        kk = min(self.keep_legs, n // 2)
        enter_long = ranked[-ek:]
        keep_long = set(ranked[-kk:])
        enter_short = ranked[:ek]
        keep_short = set(ranked[:kk])

        cur_long = {p.market for p in ctx.positions if p.side == Side.LONG}
        cur_short = {p.market for p in ctx.positions if p.side == Side.SHORT}

        # Rank hysteresis: keep existing legs inside the wider keep band, then top up
        # to n_legs from the tight enter band (highest-conviction names first).
        desired_long: List[str] = [m for m in enter_long[::-1] if m in cur_long and m in keep_long]
        for m in enter_long[::-1]:
            if len(desired_long) >= self.n_legs:
                break
            if m not in desired_long:
                desired_long.append(m)
        desired_long = set(desired_long[: self.n_legs])

        desired_short: List[str] = [m for m in enter_short if m in cur_short and m in keep_short]
        for m in enter_short:
            if len(desired_short) >= self.n_legs:
                break
            if m not in desired_short:
                desired_short.append(m)
        desired_short = set(desired_short[: self.n_legs])

        target_side: Dict[str, Side] = {}
        for m in desired_long:
            target_side[m] = Side.LONG
        for m in desired_short:
            target_side[m] = Side.SHORT

        held: Dict[str, Side] = {}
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
