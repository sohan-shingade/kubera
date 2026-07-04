"""BNB-PERP short-horizon return reversal (overreaction fade), vol-targeted.

BNB-PERP (Binance Coin) is an exchange-utility token whose price is paced by
BNB-chain activity and Binance's quarterly buyback/burn cycle, not by the macro
directional flow that drives the L1 majors. The marginal participant pushing a
1-day move in BNB is liquidation-driven and retail/headline flow, NOT a
systematic trend-following cohort: there is no large CTA/momentum-fund base that
chases a BNB breakout and extends it (those desks concentrate in BTC/ETH/SOL).
So a sharp 24h move in BNB overshoots and reverts rather than continuing. The
desk that would arbitrage the overshoot back to fair value is capacity- and
inventory-constrained: shorting an overextended BNB rally means sourcing borrow
on a token whose float is concentrated in a small set of very large holders
(Binance treasury + insiders), so borrow is lumpy/expensive, and carrying
inventory across BNB's idiosyncratic exchange/regulatory headline risk is
punitive. That limit-to-arbitrage lets short-horizon overreactions persist
briefly and revert over roughly one to two days.

We capture it with a CONTINUOUS contrarian position: standardize the trailing
24h log return by its trailing realized volatility (a z-score of the recent
move), and hold a position OPPOSITE to that z — short after an up-overshoot,
long after a down-overshoot. The exposure is linear in -z, clipped, and sized by
inverse realized volatility to a constant daily risk target so risk stays flat
through BNB's vol spikes (this keeps drawdown near the rail and converts a thin
gross edge into one that clears the rf hurdle). It is symmetric (long AND short),
so net exposure averages near zero — this is reversal alpha, NOT BNB-short beta.
Rebalanced every 8h through a no-trade band so turnover stays ~tens-of-x/yr
(fees honest) and fills are deterministic; deployment is near-continuous.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class BnbReturnReversal(Strategy):
    """BNB-PERP 24h-return reversal, contrarian exposure sized to constant risk."""

    EXEC_MARKET = "BNB-PERP"

    def __init__(
        self,
        signal_h: int = 24,               # horizon of the move we fade
        vol_window_h: int = 336,          # realized-vol lookback (sizing + z denom)
        z_cap: float = 2.0,               # z at which we hit max exposure
        rebalance_h: int = 8,             # decide every 8h
        target_daily_vol: float = 0.009,  # constant daily risk target
        band: float = 0.01,               # no-trade band on target fraction
        max_frac: float = 1.0,            # leverage cap (fraction of equity)
    ):
        self.signal_h = signal_h
        self.vol_window_h = vol_window_h
        self.z_cap = z_cap
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.band = band
        self.max_frac = max_frac
        self._cur_frac: float = 0.0
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"BnbReturnReversal(s{self.signal_h}h,vw{self.vol_window_h}h,"
            f"z{self.z_cap:.1f},rb{self.rebalance_h}h)"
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

        need = max(self.signal_h, self.vol_window_h) + 1
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD

        # Causal closes up to and including the current candle.
        closes = [c.close for c in history[-need:]] + [candle.close]
        px_now = closes[-1]
        px_sig = closes[-1 - self.signal_h]
        if px_now <= 0 or px_sig <= 0:
            return Signal.HOLD
        move = math.log(px_now / px_sig)

        # Realized vol of hourly log returns (causal).
        rets = []
        sub = closes[-(self.vol_window_h + 1):]
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        hvol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if hvol <= 0:
            return Signal.HOLD

        # z-score of the signal_h move vs its expected sd (sqrt-time scaling).
        move_sd = hvol * math.sqrt(self.signal_h)
        if move_sd <= 0:
            return Signal.HOLD
        z = move / move_sd

        # Contrarian: fade the move, linear in -z, clipped to [-1, 1].
        lean = max(-1.0, min(1.0, -z / self.z_cap))

        # Vol-target the sizing so risk is constant across regimes.
        unit = self.target_daily_vol / (hvol * math.sqrt(24.0))
        raw = lean * unit
        target = max(-self.max_frac, min(self.max_frac, raw))

        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac
        # No-trade band: ignore small adjustments to keep turnover/fills sane.
        if (cur == 0.0 or (cur > 0) == (target > 0)) and abs(target - cur) < self.band:
            return
        eq = ctx.account.equity
        if eq <= 0:
            return
        # Direction flip (or through flat): flatten then re-open clean.
        if (cur > 0 and target <= 0) or (cur < 0 and target >= 0):
            if cur != 0:
                ctx.close_position(self.EXEC_MARKET)
            self._cur_frac = 0.0
            cur = 0.0
        delta = target - cur
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._cur_frac = target
