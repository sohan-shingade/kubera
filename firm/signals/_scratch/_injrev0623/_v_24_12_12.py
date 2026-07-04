"""INJ-PERP short-horizon return reversal, volatility-targeted (microstructure contrarian).

INJ-PERP (Injective) is a mid-cap, high-idiosyncratic-vol perp whose hour-to-hour
price path is dominated by impatient directional takers (momentum bots, liquidation
unwinds, thin-book market orders) rather than by patient informed flow. The marginal
counterparty absorbing those takers is the resident market-maker / inventory desk on
Hyperliquid: it fills the aggressor, takes the other side, and is then carrying
unwanted inventory it wants to flatten. To get flat it shades its quotes to attract
the opposite flow, which mechanically pushes price back toward the pre-shock level
over the next several hours. The taker paid for immediacy; the maker is compensated
by the subsequent partial reversal. This is the classic Grossman-Miller / inventory
liquidity premium, and it shows up as negative autocorrelation of short-horizon
returns (measured IS at K=12h: corr(past12h, fwd12h) = -0.059 on INJ).

We harvest it with a CONTINUOUS contrarian: each rebalance we take a position whose
SIGN is opposite the trailing K-hour log return, sized by inverse realized volatility
to a constant daily risk target. Long AND short — we fade up-moves and down-moves
symmetrically, so this is NOT INJ-long beta and NOT a one-sided capitulation fade
(it holds a position every bar, deployment ~100%, not a sparse flush trade). The
volatility target is load-bearing twice over: it de-levers into INJ's frequent vol
spikes (where the reversal signal is noisiest and adverse selection worst) and it
keeps annualized vol high enough that the rf=5% hurdle does not dominate. A no-trade
hysteresis band on the target leverage holds turnover in the fee-viable range
(~rebalance every 12h with a 0.10 band → effective turnover well under 500x/yr).
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class InjShortRevContrarian(Strategy):
    """INJ-PERP contrarian: fade the trailing K-hour return, inverse-vol sized."""

    EXEC_MARKET = "INJ-PERP"

    def __init__(
        self,
        lookback_h: int = 24,           # trailing return horizon to fade
        vol_window_h: int = 168,        # realized-vol lookback (1 week)
        rebalance_h: int = 12,          # decide every 12h
        target_daily_vol: float = 0.012,
        band: float = 0.10,             # no-trade hysteresis on target fraction
        max_frac: float = 1.0,
    ):
        self.lookback_h = lookback_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.band = band
        self.max_frac = max_frac
        self._cur_frac: float = 0.0
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"InjShortRevContrarian(k{self.lookback_h}h,rb{self.rebalance_h}h,"
            f"tv{self.target_daily_vol:.3f})"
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

        need = max(self.lookback_h, self.vol_window_h) + 1
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD

        closes = [c.close for c in history[-need:]] + [candle.close]
        px_now = closes[-1]
        px_lb = closes[-1 - self.lookback_h]
        if px_now <= 0 or px_lb <= 0:
            return Signal.HOLD
        trail = math.log(px_now / px_lb)

        rets = []
        sub = closes[-(self.vol_window_h + 1):]
        for a, b in zip(sub[:-1], sub[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD

        # CONTRARIAN: position sign is OPPOSITE the trailing return.
        sign = -1.0 if trail > 0 else (1.0 if trail < 0 else 0.0)
        raw = sign * self.target_daily_vol / (vol * math.sqrt(24.0))
        target = max(-self.max_frac, min(self.max_frac, raw))

        # Hysteresis: skip small adjustments to keep turnover honest, but always
        # act on a sign flip (that is the signal changing, not noise).
        if (target == 0.0 or (target > 0) == (self._cur_frac > 0)) and \
           abs(target - self._cur_frac) < self.band:
            return Signal.HOLD

        self._rebalance_to(target, candle.close, ctx)
        return Signal.HOLD

    def _rebalance_to(self, target: float, price: float, ctx) -> None:
        if price <= 0:
            return
        cur = self._cur_frac
        eq = ctx.account.equity
        if eq <= 0:
            return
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
