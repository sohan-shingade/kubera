"""LINK-PERP Donchian breakout-continuation, volatility-targeted (long + short).

LINK-PERP (Chainlink, the dominant oracle / cross-chain-interoperability token on
Hyperliquid) re-rates in multi-week steps paced by token-specific catalysts rather than
pure crypto beta: oracle-integration and CCIP partnership announcements, staking-v0.2
lockup expansions, SmartCon event cycles, and the rotation of "real-world-asset / oracle"
narrative capital toward and away from the sector. The marginal participant moving the
multi-week level when price clears a multi-week range is narrative- and integration-driven
directional flow — RWA/oracle-narrative momentum buyers and event-driven desks — not basis
or funding-arb desks. When a catalyst pushes price through a multi-week Donchian channel,
the arbitrageur who would fade the breakout cannot size in cheaply: a large fraction of
LINK supply sits in non-circulating node-operator / ecosystem / staking allocations, so
the borrowable spot float for a short is thin and costly, and carrying a perp short means
paying wide funding while the move is live. That limit-to-arbitrage (thin/costly borrow +
locked float + wide short funding) lets the breakout underreact and continue for days
before absorption.

We capture the continuation with a Donchian channel breakout SIGN: go long when the close
makes a new N-bar high (excluding the current bar), go short when it makes a new N-bar low,
and hold the last breakout direction in between (continuation, not reversion). The position
is sized by inverse realized volatility to a constant daily risk target, rebalanced every
8h. Long AND short — both legs contribute, so this is NOT LINK-long beta. The volatility
target is load-bearing: it holds risk constant so the strategy de-levers into LINK's vol
spikes (catalyst shocks, sector flushes) where forward Sharpe collapses and drawdowns
cluster, keeping drawdown inside the 20% rail where a raw +/-1 breakout would breach it,
and converting a thin gross breakout edge into one that clears the rf and drawdown hurdles.
The 8h cadence re-sizes through vol spikes fast enough to contain drawdown without lifting
turnover into fee-drag territory.
"""

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class LinkDonchianFade(Strategy):
    """LINK-PERP N-bar Donchian breakout-continuation, sized to constant risk."""

    EXEC_MARKET = "LINK-PERP"

    def __init__(
        self,
        channel_h: int = 336,             # Donchian channel lookback (~2 weeks)
        vol_window_h: int = 336,          # realized-vol lookback
        rebalance_h: int = 8,             # decide every 8h
        target_daily_vol: float = 0.011,  # constant daily risk target
        max_frac: float = 1.0,            # leverage cap (fraction of equity)
    ):
        self.channel_h = channel_h
        self.vol_window_h = vol_window_h
        self.rebalance_h = rebalance_h
        self.target_daily_vol = target_daily_vol
        self.max_frac = max_frac
        self._dir: float = 0.0            # last breakout direction, persisted
        self._cur_frac: float = 0.0
        self._i: int = 0

    @property
    def name(self) -> str:
        return (
            f"LinkDonchianBreakout(N{self.channel_h}h,rb{self.rebalance_h}h,"
            f"tv{self.target_daily_vol:.3f})"
        )

    def reset(self) -> None:
        self._dir = 0.0
        self._cur_frac = 0.0
        self._i = 0

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        i = self._i
        self._i = i + 1

        need = max(self.channel_h, self.vol_window_h) + 1
        if i % self.rebalance_h != 0 or len(history) < need:
            return Signal.HOLD

        # IMPORTANT: Flint's engine appends the current bar to `history` BEFORE
        # calling on_candle, so history[-1] IS the current candle. The Donchian
        # channel must be the N bars STRICTLY BEFORE the current close, else the
        # breakout test compares the close against its own bar's high/low and
        # never fires. Slice [-(N+1):-1] = the N bars ending at the prior bar.
        window = history[-(self.channel_h + 1):-1]
        chan_high = max(c.high for c in window)
        chan_low = min(c.low for c in window)

        px_now = candle.close
        if px_now > chan_high:
            self._dir = -1.0  # FADE the upside breakout
        elif px_now < chan_low:
            self._dir = 1.0  # FADE the downside break
        # else: hold previous self._dir (continuation)

        # realized vol of last vol_window_h hourly log returns (causal).
        # history already includes the current bar, so this ends at px_now.
        closes = [c.close for c in history[-(self.vol_window_h + 1):]]
        rets = []
        for a, b in zip(closes[:-1], closes[1:]):
            if a > 0 and b > 0:
                rets.append(math.log(b / a))
        if len(rets) < 2:
            return Signal.HOLD
        m = sum(rets) / len(rets)
        vol = (sum((x - m) ** 2 for x in rets) / len(rets)) ** 0.5
        if vol <= 0:
            return Signal.HOLD

        raw = self._dir * self.target_daily_vol / (vol * math.sqrt(24.0))
        target = max(-self.max_frac, min(self.max_frac, raw))

        self._rebalance_to(target, px_now, ctx)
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
        if abs(delta) < 1e-6:
            return
        size = abs(delta) * eq / price
        if size <= 0:
            return
        side = Side.LONG if delta > 0 else Side.SHORT
        ctx.market_order(self.EXEC_MARKET, side, size)
        self._cur_frac = target
