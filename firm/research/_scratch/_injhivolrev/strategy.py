"""BNB-PERP high-vol-gated flush reversion (cascade-overextension fade).

BNB-PERP (Binance exchange-token perp on Hyperliquid, Pyth-priced) is moved away
from fair value in HIGH realized-volatility regimes by FORCED, price-insensitive
flow: the HL liquidation engine market-sells (or covers) levered inventory into a
cascade and panic retail piles onto the move. That forced cohort completes over a
few hours. The participants who restore fair value — HL market-makers reloading
inventory and discretionary dip-buyers / mean-reversion desks — are capacity-
constrained mid-cascade (inventory / VaR limits, the funding cost of carrying the
catch through continued vol), so a short-horizon overextension persists briefly and
then reverts as the forced flow exhausts. The friction is the liquidation engine's
price-insensitive fills versus slow, balance-sheet-constrained risk absorbers, and
the reward for warehousing that risk during peak vol is not arbed away because the
absorbers are few and most constrained exactly when the opportunity is largest.

We measure overextension as a 48h z-score of the close versus its trailing 48h mean,
and we ONLY fade it when the trailing 168h realized vol sits in the upper half of its
trailing 720h distribution (a forced-flow / cascade regime). The regime gate is
load-bearing: in LOW-vol regimes there is no forced flow and balanced directional
drift CONTINUES (the already-booked low-vol-breakout lane), so an ungated fade bleeds.
Position is a CONTINUOUS, symmetric fade — target fraction = clip(-z/1.5, -1, 1)
scaled by an inverse-realized-vol weight to a constant daily risk target — so it is
long after down-flushes and short after up-spikes (NOT BNB-long beta), de-levers into
the most violent vol, and stays deployed across the high-vol regime (~half of all
bars) rather than firing on rare single events. Rebalanced every 6h to hold turnover
inside the fee budget. BNB is chosen because its exchange-token flow is idiosyncratic
and low-beta to the L1 complex, so this is uncorrelated with the existing momentum book.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class InjHiVolFlushReversion(Strategy):
    """BNB-PERP 48h z-score fade, active only in high realized-vol regimes, inverse-vol sized."""

    EXEC_MARKET = "INJ-PERP"

    def __init__(
        self,
        z_window_h: int = 48,             # SMA + std window for the overextension z-score
        vol_window_h: int = 168,          # trailing realized-vol window (regime measure)
        vol_hist_h: int = 720,            # window over which the vol percentile is taken
        vol_pctile: float = 0.50,         # trade only when current vol > this pctile of its hist
        rebalance_h: int = 12,             # decide every 6h
        z_scale: float = 1.5,             # z normaliser inside the clip
        target_daily_vol: float = 0.006,  # constant daily risk target (inverse-vol weight)
        max_frac: float = 1.0,            # leverage cap (fraction of equity)
        deadband: float = 0.10,           # skip re-trade if target frac moves < this
    ):
        self.z_window_h = z_window_h
        self.vol_window_h = vol_window_h
        self.vol_hist_h = vol_hist_h
        self.vol_pctile = vol_pctile
        self.rebalance_h = rebalance_h
        self.z_scale = z_scale
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._cur_frac: float = 0.0
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"InjHiVolFlushReversion(z{self.z_window_h}h,rv{self.vol_window_h}h,"
            f"p{self.vol_pctile:.2f},rb{self.rebalance_h}h)"
        )

    def reset(self) -> None:
        self._cur_frac = 0.0
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1

        # Need enough history for the vol-percentile window (the longest lookback).
        need = self.vol_hist_h + self.vol_window_h + 2
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD

        # Flint appends the current bar to `history` before calling on_candle
        # (history[-1] IS the current candle). Build an explicit causal series.
        closes = [c.close for c in history[-need:]] + [candle.close]
        if any(p <= 0 for p in closes[-(self.z_window_h + 1):]):
            return Signal.HOLD

        # --- overextension z-score over the last z_window_h closes (causal) ---
        win = closes[-self.z_window_h:]
        mean = sum(win) / len(win)
        var = sum((p - mean) ** 2 for p in win) / len(win)
        std = math.sqrt(var)
        if std <= 0:
            return Signal.HOLD
        z = (closes[-1] - mean) / std

        # --- hourly log returns, for realized vol both now and historically ---
        rets = []
        for a, b in zip(closes[:-1], closes[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
            else:
                rets.append(0.0)

        def rvol(end_idx: int) -> float:
            sub = rets[end_idx - self.vol_window_h:end_idx]
            if len(sub) < 2:
                return 0.0
            m = sum(sub) / len(sub)
            return math.sqrt(sum((x - m) ** 2 for x in sub) / len(sub))

        cur_vol = rvol(len(rets))
        if cur_vol <= 0:
            return Signal.HOLD

        # vol-regime percentile: current vol vs its trailing distribution.
        hist_vols = [rvol(end) for end in range(len(rets) - self.vol_hist_h, len(rets), 24)]
        hist_vols = [v for v in hist_vols if v > 0]
        if len(hist_vols) < 5:
            return Signal.HOLD
        rank = sum(1 for v in hist_vols if v <= cur_vol) / len(hist_vols)

        # LOW-vol regime -> stand aside (that regime continues, it does not revert).
        if rank < self.vol_pctile:
            self._rebalance_to(0.0, candle.close, ctx)
            return Signal.HOLD

        # HIGH-vol regime -> continuous symmetric fade, inverse-vol sized.
        invvol_w = self.target_daily_vol / (cur_vol * math.sqrt(24.0))
        raw = max(-1.0, min(1.0, -z / self.z_scale)) * invvol_w
        target = max(-self.max_frac, min(self.max_frac, raw))
        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac
        eq = ctx.account.equity
        if eq <= 0:
            return
        # Direction flip (or moving through flat): flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.EXEC_MARKET)
            self._cur_frac = 0.0
            cur = 0.0
        delta = target - cur
        if abs(delta) < self.deadband and not ((cur>0)!=(target>0) and target!=0):
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._cur_frac = target
