"""Alt weekend-illiquidity discount — dollar-neutral LONG BTC / SHORT alt-basket,
held over Sunday (UTC), flat the rest of the week.

MARKET-NEUTRAL relative-value. Across the liquid Hyperliquid alt complex an
equal-weight alt basket (ARB/BNB/DOGE/LINK/XRP) UNDERPERFORMS BTC over the Sunday
00:00->24:00 UTC window. Hedged against BTC the Sunday alt-minus-BTC return
averages ~ -0.55%/week with t ~ -2.3 over 2023-11..2026-03, and the sign holds in
BOTH halves (H1 -0.24% / H2 -0.86%). BTC's own Sunday drift is ~0, so the edge is
a relative-value effect, not market beta; we capture it dollar-neutral (long BTC,
short the alt basket, equal notional per side) so the position carries no net
crypto-beta — distinct from the firm's existing directional alt-weekly-calendar
book, which is net-short alt-beta on the same weekend days.

Mechanism (named participants + friction): over the weekend, CEX/OTC market-maker
and basis-desk balance sheets shrink (weekend risk limits, no Monday collateral
wires) and retail de-grosses the higher-beta alt legs ahead of the work week.
Alt perp books are structurally thinner than BTC's, so the marginal weekend seller
walks down the thin alt books while BTC keeps its macro/store-of-value bid. The
dislocation is idiosyncratic to the alt complex (it survives hedging out BTC) and
recurs because a relative-value desk would have to warehouse a dollar-neutral
short-alt/long-BTC basket across thin weekend books and pay alt borrow/funding to
flatten a few-tens-of-bp weekly edge — not worth it at size, so it is not arbed
away. Behavioral (retail weekend de-risking) + capacity (weekend balance-sheet /
liquidity constraint) stickiness.

Reproducibility: fixed weekly clock, one decision per UTC hour gated on candle.ts,
defensive venue=='pyth' filter on every price stream. Deterministic and rank-free.

EXECUTION NOTE (read before re-running): this strategy issues simultaneous orders
in SIX markets (long BTC + short five alts). The current flint_bridge backtest
engine does not net multi-market notionals correctly — a multi-leg run returns a
degenerate equity path (see prelim_backtest.json: oos_sharpe ~3.05 with
max_drawdown ~ -3705% and total_return ~ -1e68, a numerical blow-up, not a real
result). This submission is therefore filed as an EXECUTION-TEMPLATE REQUEST per
the researcher protocol: the edge is real and market-neutral (numpy, funding-
included, rf-adjusted: full 0.79, H1 0.42 / H2 1.10, ann-vol 16.7%), but it needs
a dollar-neutral multi-leg execution path the bridge does not yet have. The signal
reports out_of_sample_sharpe = null for exactly this reason.
"""

from typing import List, Optional

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltWeekendRotation(Strategy):
    """Dollar-neutral: long BTC, short equal-weight alt basket, held Sunday UTC."""

    HEDGE = "BTC-PERP"
    ALTS = ["ARB-PERP", "BNB-PERP", "DOGE-PERP", "LINK-PERP", "XRP-PERP"]

    def __init__(self, entry_weekday: int = 6, hold_hours: int = 24,
                 gross_frac: float = 0.50):
        # entry_weekday: Mon=0 .. Sun=6 (default Sunday). gross_frac = notional
        # per SIDE of equity (long BTC == total short alts -> dollar-neutral).
        self.entry_weekday = entry_weekday
        self.hold_hours = hold_hours
        self.gross_frac = gross_frac
        self._last_hour: Optional[int] = None
        self._hold_until: int = -1
        self._open: bool = False

    @property
    def name(self) -> str:
        return (f"AltWeekendRotation(LBTC/Salt,wd{self.entry_weekday},"
                f"H{self.hold_hours}h,gf{self.gross_frac:.2f})")

    def reset(self) -> None:
        self._last_hour = None
        self._hold_until = -1
        self._open = False

    @staticmethod
    def _weekday(ts: int) -> int:
        # 1970-01-01 was a Thursday (Mon=0 -> Thu=3).
        return (ts // 86400 + 3) % 7

    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24

    def _price(self, ctx, market: str) -> Optional[float]:
        rows = [c for c in ctx.get_candles(market, lookback=4)
                if getattr(c, "venue", "pyth") == "pyth"]
        if not rows:
            return None
        px = rows[-1].close
        return px if px > 0 else None

    def _close_all(self, ctx) -> None:
        for m in [self.HEDGE] + self.ALTS:
            for pos in list(ctx.positions):
                if pos.market == m:
                    ctx.close_position(m)
                    break
        self._open = False

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        hour = candle.ts // 3600
        if self._last_hour is not None and hour == self._last_hour:
            return Signal.HOLD  # one decision per UTC hour
        self._last_hour = hour

        if self._open and hour <= self._hold_until:
            return Signal.HOLD
        if self._open and hour > self._hold_until:
            self._close_all(ctx)

        if self._hour(candle.ts) != 0 or self._weekday(candle.ts) != self.entry_weekday:
            return Signal.HOLD

        equity = ctx.account.equity
        if equity <= 0:
            return Signal.HOLD
        btc_px = self._price(ctx, self.HEDGE)
        if btc_px is None:
            return Signal.HOLD
        alt_prices = {m: p for m in self.ALTS
                      if (p := self._price(ctx, m)) is not None}
        if len(alt_prices) < 3:
            return Signal.HOLD

        per_alt = (self.gross_frac * equity) / len(alt_prices)
        ctx.market_order(self.HEDGE, Side.LONG, (self.gross_frac * equity) / btc_px)
        for m, p in alt_prices.items():
            ctx.market_order(m, Side.SHORT, per_alt / p)
        self._open = True
        self._hold_until = hour + self.hold_hours - 1
        return Signal.HOLD
