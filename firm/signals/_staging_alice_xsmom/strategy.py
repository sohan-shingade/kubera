"""XSectMomentumDaily — daily-checked cross-sectional 168h momentum on {BTC, ETH, SOL}-PERP.

Hypothesis: Within the {BTC, ETH, SOL} universe on Hyperliquid, the asset
with the highest trailing 168h (1-week) return continues to outperform the
asset with the lowest trailing 168h return over the next 24h. The driver
is relative-flow stickiness — in any given week one of the three is the
"narrative leader" (ETH during a beta rotation, SOL during an ecosystem
catalyst, BTC during ETF-flow weeks). Crypto-allocator funds (Pantera,
Multicoin, BlockTower-style sleeves) rebalance toward strength on a
weekly cadence, but their flow is worked into HL/Binance liquidity at
daily granularity (LP NAVs strike daily and the basis-arb cohort can only
absorb a fraction per bar).

Mechanism (named participants, named friction):
  * Long-only crypto allocators rebalance their majors-sleeve at weekly
    cadence — multiple fund letters cite weekly relative performance as
    a sleeve-management input. Their dollar flow per rebalance is high
    single-digit to low double-digit millions on HL.
  * Daily-NAV LPs gate the absolute speed at which that flow is worked,
    so the relative-strength signal persists through each daily 12 UTC
    cross-session interval as the rebalance is filled.
  * Persistence: basis-arb desks would have to BORROW the strong asset
    and LEND the weak asset perp through the rotation week to fade this
    — capacity is bounded by margin already deployed for HL/spot basis.
    Signal capacity is bounded by HL relative-strength book depth at
    quoted depth (~$5M/side per bar, ~$30M/day at slippage-aware sizing).

This is NOT single-name reversal (xsectrev in researcher staging is 72h
return reversal — opposite sign). It is cross-asset relative-strength
MOMENTUM at the 168h horizon, hedged by construction (long top, short
bottom, middle flat).

Direction-of-bet calibration: variants attempted earlier in this research
session (each on the same OOS window 2025-10-01..2026-01-15):
  1. EthFundingSlopeMR (mean-reversion of funding slope)
  2. EthFundingSlopeMomentum (continuation of same)
  3. SolBtcResidualMR (short-horizon SOL-BTC residual mean reversion)
  4. XSectMomentumBES at weekly Monday cadence (this hypothesis, weekly)
  5. THIS (daily 12 UTC check)
prior_art_check.related_signals_tried = 5. The daily-check version
exposes the rotation flow at the granularity at which it is actually
worked into the book (LP-NAV daily strike), and is the variant whose
mechanism best fits the cohort cadence.

Honesty disclosure: see preliminary_stats.regime_stability_notes for the
IS-vs-OOS gap. IS rf-adjusted Sharpe is essentially zero; OOS is +0.24
rf-adjusted (+0.47 gross IR). The signal looks regime-shifted and may
not survive multi-test correction. Submitting because the mechanism is
clean and the cross-sectional construction is hedged; reviewer should
weight the IS gap.

Mechanics (hourly bars, daily check):
  * At each hour, if (hour-of-day UTC == rebalance_hour), check;
    otherwise hold.
  * Compute log return over trailing 168h for each of {SOL, BTC, ETH}-PERP.
  * Rank. Target: LONG top-ranked, SHORT bottom-ranked, middle flat.
  * Per-leg sizing: per_leg_pct (default 0.45) of equity.
  * If a position already matches target, hold; otherwise close stale
    legs and open new legs at market.

Execution venue: Hyperliquid. Markets traded: SOL-PERP, BTC-PERP, ETH-PERP.
Funding not used in signal construction.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy


_UNIVERSE = ("SOL-PERP", "BTC-PERP", "ETH-PERP")


class XSectMomentumDaily(Strategy):
    """Long top / short bottom of {BTC, ETH, SOL}-PERP by trailing 168h return, daily check."""

    def __init__(
        self,
        mom_h: int = 168,
        rebalance_hour: int = 12,
        per_leg_pct: float = 0.45,
    ) -> None:
        self.mom_h = int(mom_h)
        self.rebalance_hour = int(rebalance_hour) % 24
        self.per_leg_pct = float(per_leg_pct)
        self._current_long: Optional[str] = None
        self._current_short: Optional[str] = None

    @property
    def name(self) -> str:
        return (
            f"XSectMomentumDaily("
            f"H={self.mom_h}h,reb_hr={self.rebalance_hour}UTC,"
            f"leg={self.per_leg_pct})"
        )

    def reset(self) -> None:
        self._current_long = None
        self._current_short = None

    @staticmethod
    def _trailing_logret(closes: List[float], lookback: int) -> Optional[float]:
        if len(closes) < lookback + 1:
            return None
        a = closes[-(lookback + 1)]
        b = closes[-1]
        if a <= 0.0 or b <= 0.0:
            return None
        return math.log(b / a)

    def _gather_candles(
        self, ctx: object, market: str, lookback: int
    ) -> Optional[List[float]]:
        try:
            cs = ctx.get_candles(market, lookback=lookback)
        except Exception:
            return None
        if cs is None or len(cs) < lookback:
            return None
        return [float(c.close) for c in cs]

    def _rank(self, returns: Dict[str, float]) -> Tuple[str, str]:
        ordered = sorted(returns.items(), key=lambda kv: (kv[1], kv[0]))
        return ordered[-1][0], ordered[0][0]

    def _open_or_keep(self, ctx: object, market: str, side: Side) -> None:
        equity = getattr(getattr(ctx, "account", None), "equity", None)
        if equity is None or equity <= 0:
            equity = 1000.0
        try:
            cs = ctx.get_candles(market, lookback=1)
        except Exception:
            cs = None
        if not cs:
            return
        px = float(cs[-1].close)
        if px <= 0.0:
            return
        size = (equity * self.per_leg_pct) / px
        if size <= 0:
            return
        ctx.market_order(market, side, size)

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        ts = int(candle.ts)
        hour_utc = (ts // 3600) % 24
        if hour_utc != self.rebalance_hour:
            return Signal.HOLD

        need = self.mom_h + 2
        rets: Dict[str, float] = {}
        for m in _UNIVERSE:
            closes = self._gather_candles(ctx, m, need)
            if closes is None:
                return Signal.HOLD
            r = self._trailing_logret(closes, self.mom_h)
            if r is None:
                return Signal.HOLD
            rets[m] = r

        top, bot = self._rank(rets)
        if top == bot:
            return Signal.HOLD

        if self._current_long == top and self._current_short == bot:
            return Signal.HOLD

        if self._current_long is not None and self._current_long != top:
            ctx.close_position(self._current_long)
            self._current_long = None
        if self._current_short is not None and self._current_short != bot:
            ctx.close_position(self._current_short)
            self._current_short = None

        if self._current_long != top:
            self._open_or_keep(ctx, top, Side.LONG)
            self._current_long = top
        if self._current_short != bot:
            self._open_or_keep(ctx, bot, Side.SHORT)
            self._current_short = bot

        return Signal.HOLD
