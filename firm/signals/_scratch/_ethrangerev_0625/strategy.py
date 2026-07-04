"""ETH-PERP range-regime mean reversion, gated by Kaufman Efficiency Ratio.

Short-horizon deviations from a 2-day moving average mean-revert ONLY when the
market is in a low-directionality (ranging) regime. In a ranging tape the
marginal participant is the inventory-cycling market maker / HLP, not informed
directional flow: with no persistent order-flow imbalance price oscillates
around fair value and a transient deviation from the 48h MA is a liquidity-demand
spike that reverts within ~1 day. The thin per-round-trip edge (tens of bps)
keeps dedicated stat-arb desks out (capacity / attention limited on a single
mid-cap perp), so the overshoot is not fully arbed. In a TRENDING regime (high
Efficiency Ratio) informed flow dominates and the deviation is the start of a
real move, so fading it loses — the Kaufman ER gate (only trade when ER below
threshold) is load-bearing, removing the trend-regime losses that kill naive
mean reversion.

Position is sized by inverse realized vol to a constant daily risk target, long
AND short symmetrically (fade up-deviations short, down-deviations long), so this
is not ETH-long beta. Exit on mean-touch (|z| < z_exit), on regime flip to
trending, or on opposite-extreme flip.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class EthRangeRegimeReversion(Strategy):
    """ETH-PERP MA-deviation reversion, active only in low-ER (ranging) regime."""

    MARKET = "ETH-PERP"

    def __init__(
        self,
        ma_window: int = 48,            # moving-average lookback (~2 days)
        z_window: int = 168,            # deviation z-score lookback (~1 week)
        er_window: int = 168,           # Kaufman Efficiency Ratio lookback
        er_thr: float = 0.40,           # trade only when ER < er_thr (ranging)
        z_thr: float = 2.0,             # entry: |z| > z_thr
        z_exit: float = 0.5,            # exit when |z| < z_exit (mean touch)
        vol_window: int = 168,          # realized-vol lookback for sizing
        target_daily_vol: float = 0.006,
        max_frac: float = 1.0,
        deadband: float = 0.05,
    ):
        self.ma_window = ma_window
        self.z_window = z_window
        self.er_window = er_window
        self.er_thr = er_thr
        self.z_thr = z_thr
        self.z_exit = z_exit
        self.vol_window = vol_window
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self.deadband = deadband
        self._cur_frac = 0.0  # signed fraction of equity currently held

    @property
    def name(self) -> str:
        return (
            f"EthRangeRegimeReversion(ma{self.ma_window}h,z{self.z_thr},"
            f"er{self.er_thr:.2f})"
        )

    def reset(self) -> None:
        self._cur_frac = 0.0

    # ---- indicators -------------------------------------------------------
    def _zscore(self, closes: List[float]) -> Optional[float]:
        """z-score of log-deviation of last close from its trailing MA."""
        need = self.ma_window + self.z_window + 1
        if len(closes) < need:
            return None
        devs = []
        # build the deviation series over the z_window most recent bars
        for k in range(self.z_window):
            idx = len(closes) - self.z_window + k
            window = closes[idx - self.ma_window + 1: idx + 1]
            ma = sum(window) / len(window)
            px = closes[idx]
            if ma <= 0 or px <= 0:
                return None
            devs.append(math.log(px / ma))
        mean = sum(devs) / len(devs)
        var = sum((d - mean) ** 2 for d in devs) / len(devs)
        sd = var ** 0.5
        if sd <= 0:
            return None
        return (devs[-1] - mean) / sd

    def _efficiency_ratio(self, closes: List[float]) -> Optional[float]:
        if len(closes) < self.er_window + 1:
            return None
        seg = closes[-(self.er_window + 1):]
        net = abs(seg[-1] - seg[0])
        path = sum(abs(b - a) for a, b in zip(seg[:-1], seg[1:]))
        if path <= 0:
            return None
        return net / path

    def _inv_vol_frac(self, closes: List[float]) -> Optional[float]:
        sub = closes[-(self.vol_window + 1):]
        rets = []
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return None
        mean = sum(rets) / len(rets)
        vol = (sum((x - mean) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return None
        return self.target_daily_vol / (vol * math.sqrt(24.0))

    # ---- main -------------------------------------------------------------
    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD

        # Single-market backtest: use the `history` arg (ctx.get_candles is a
        # no-op on the Rust path). history includes the current candle as [-1].
        need = self.ma_window + self.z_window + 2
        if history is None or len(history) < need:
            return Signal.HOLD
        closes = [c.close for c in history]
        price = closes[-1]
        if price <= 0:
            return Signal.HOLD

        z = self._zscore(closes)
        er = self._efficiency_ratio(closes)
        if z is None or er is None:
            return Signal.HOLD

        ranging = er < self.er_thr

        # ---- decide target signed fraction ----
        target = self._cur_frac  # default: hold
        if self._cur_frac == 0.0:
            if ranging and z > self.z_thr:
                target = -1.0   # fade up-deviation -> short
            elif ranging and z < -self.z_thr:
                target = 1.0     # fade down-deviation -> long
        else:
            # in a position: exit on mean touch or regime flip to trending
            if abs(z) < self.z_exit or not ranging:
                target = 0.0
            # flip if pushed to opposite extreme while still ranging
            elif ranging and self._cur_frac > 0 and z > self.z_thr:
                target = -1.0
            elif ranging and self._cur_frac < 0 and z < -self.z_thr:
                target = 1.0

        if target == 0.0:
            if self._cur_frac != 0.0:
                ctx.close_position(self.MARKET)
                self._cur_frac = 0.0
            return Signal.HOLD

        # size the (entry/flip) by inverse vol
        ivf = self._inv_vol_frac(closes)
        if ivf is None:
            return Signal.HOLD
        signed_target = (1.0 if target > 0 else -1.0) * min(self.max_frac, ivf)

        if abs(signed_target - self._cur_frac) < self.deadband:
            return Signal.HOLD

        # flip through flat: flatten first
        if (self._cur_frac > 0 and signed_target < 0) or (
            self._cur_frac < 0 and signed_target > 0
        ):
            ctx.close_position(self.MARKET)
            self._cur_frac = 0.0

        delta = signed_target - self._cur_frac
        size = abs(delta) * eq / price
        if size <= 0:
            self._cur_frac = signed_target
            return Signal.HOLD
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.MARKET, side, size)
        self._cur_frac = signed_target
        return Signal.HOLD
