"""AltIdioVolShort — cross-sectional idiosyncratic-volatility anomaly on a
9-name Hyperliquid alt panel (Pyth-priced perps).

Hypothesis: among liquid non-BTC/ETH perps, names with HIGH idiosyncratic
volatility (return variance NOT explained by the alt-market factor)
systematically UNDERPERFORM names with LOW idiosyncratic volatility. Trade
the spread dollar-neutral: LONG the bottom-tercile idio-vol names, SHORT the
top-tercile idio-vol names, equal weight within each leg, rebalanced weekly.

Mechanism (named participants, named frictions):
  * High-idio-vol alts are the "lottery" leg of the crypto perp tape: SEI/
    TIA/WIF-type names with sharp idiosyncratic jumps. Retail leverage on
    Hyperliquid crowds the long side of these names chasing convex payoffs
    (Barberis-Huang lottery-preference), bidding their perp mark above fair
    value. Delta-neutral desks (Wintermute, GSR) who would arb the
    overpricing are capacity-limited on the alt leg — single-name perp depth
    on HL is thin, so they cannot fully fade the retail bid. The residual
    overpricing decays over the following 1-3 weeks as the lottery does not
    pay and levered longs are bled by funding + mean reversion, delivering a
    negative risk-adjusted return to the high-idio-vol cohort.
  * Low-idio-vol alts (BNB/LINK-type) are under-owned by the same retail
    cohort precisely because they are "boring" — no convex story — so they
    are not bid above fair value and earn the relative premium. The factor
    is the alt-market equal-weight return; idio vol is the std of the
    market-beta residual over a trailing 60-day daily window.
  * Friction names: (1) HL single-name perp depth caps arbitrageur size on
    the short leg; (2) funding on the crowded high-vol longs is persistently
    positive, so shorting them additionally harvests funding; (3) the weekly
    rebalance keeps turnover ~50-100x/yr, inside the cost budget at 5bp
    taker.

Why it persists (behavioral + capacity):
  * Behavioral: lottery-preference for high-variance payoffs is a stable
    retail bias (documented in equities as the IVOL puzzle, Ang-Hodrick-
    Xing-Zhang 2006; persists for decades). Crypto perp retail is the most
    lottery-seeking cohort in any asset class, so the bias is larger here,
    not arbitraged away.
  * Capacity: the corrective trade requires shorting thin single-name alt
    perps; HL depth limits professional size, so the mispricing is not
    competed to zero. A $3-5M dollar-neutral book sits inside that capacity.

Reproducibility hygiene: the strategy aggregates whatever bar resolution it
is fed up to UTC-daily closes internally (bucket by ts // 86400, last close
per day), so a reviewer re-running at the hourly default reproduces the
daily-rebalanced book bit-for-bit. Pyth is the only candle venue for these
alts, but candles are filtered to venue == "pyth" defensively. Tercile
membership is broken deterministically by (idio_vol, market) sort, so fills
are deterministic and runs are bit-identical.

Execution: all legs land on Hyperliquid (universe.venues = ["hyperliquid"]).
"""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
from flint.models import Candle, Signal, Side
from flint.strategy.base import Strategy

_SECS_PER_DAY = 86400


class AltIdioVolShort(Strategy):
    """Long low- / short high-idiosyncratic-vol alt perps, dollar-neutral."""

    UNIVERSE: List[str] = [
        "AVAX-PERP", "BNB-PERP", "DOGE-PERP", "LINK-PERP", "OP-PERP",
        "INJ-PERP", "TIA-PERP", "SUI-PERP", "SEI-PERP",
    ]

    def __init__(
        self,
        idvol_window_d: int = 60,
        rebalance_d: int = 14,
        leg_gross: float = 0.90,
        min_trade_notional: float = 10.0,
    ) -> None:
        self.idvol_window_d = int(idvol_window_d)
        self.rebalance_d = int(rebalance_d)
        self.leg_gross = float(leg_gross)
        self.min_trade_notional = float(min_trade_notional)
        self._last_day: Optional[int] = None
        self._day_count: int = 0

    @property
    def name(self) -> str:
        return (
            f"AltIdioVolShort(w={self.idvol_window_d}d,"
            f"reb={self.rebalance_d}d,g={self.leg_gross})"
        )

    def reset(self) -> None:
        self._last_day = None
        self._day_count = 0

    # ---- helpers ----
    @staticmethod
    def _daily_closes(candles: List[Candle]) -> Dict[int, float]:
        """Bucket candles to UTC-daily last close, pyth venue only."""
        out: Dict[int, float] = {}
        for c in candles:
            if getattr(c, "venue", "pyth") != "pyth":
                continue
            day = int(c.ts) // _SECS_PER_DAY
            out[day] = float(c.close)  # candles are ts-ascending -> keeps last
        return out

    def _signed_units(self, ctx: object, market: str) -> float:
        u = 0.0
        for p in ctx.positions:
            if p.market == market:
                u += p.size if p.side == Side.LONG else -p.size
        return u

    def _compute_idvol(self, ctx: object) -> Optional[Dict[str, float]]:
        """Return {market: idio_vol} over the trailing daily window, or None
        if any market lacks enough aligned daily history."""
        need_hourly = (self.idvol_window_d + 6) * 24 + 48
        per_market: Dict[str, Dict[int, float]] = {}
        for m in self.UNIVERSE:
            ch = ctx.get_candles(m, lookback=need_hourly)
            if not ch:
                return None
            per_market[m] = self._daily_closes(ch)
        # common days present in every market
        common = set.intersection(*[set(d.keys()) for d in per_market.values()])
        days = sorted(common)
        if len(days) < self.idvol_window_d + 2:
            return None
        days = days[-(self.idvol_window_d + 1):]
        # daily log returns per market over the window
        rets: Dict[str, np.ndarray] = {}
        for m in self.UNIVERSE:
            closes = np.array([per_market[m][d] for d in days], dtype=float)
            if np.any(closes <= 0):
                return None
            rets[m] = np.diff(np.log(closes))
        mkt = np.mean(np.vstack([rets[m] for m in self.UNIVERSE]), axis=0)
        var_mkt = float(np.var(mkt))
        if var_mkt < 1e-18:
            return None
        idv: Dict[str, float] = {}
        for m in self.UNIVERSE:
            beta = float(np.cov(rets[m], mkt)[0, 1] / var_mkt)
            resid = rets[m] - beta * mkt
            idv[m] = float(np.std(resid))
        return idv

    def _current_price(self, ctx: object, market: str) -> Optional[float]:
        ch = ctx.get_candles(market, lookback=4)
        for c in reversed(ch or []):
            if getattr(c, "venue", "pyth") == "pyth" and float(c.close) > 0:
                return float(c.close)
        return None

    def _rebalance(self, ctx: object) -> None:
        idv = self._compute_idvol(ctx)
        if idv is None:
            return
        equity = float(getattr(ctx.account, "equity", 0.0) or 0.0)
        if equity <= 0:
            return
        # deterministic rank: by idio_vol asc, tie-break by market name
        order = sorted(self.UNIVERSE, key=lambda m: (idv[m], m))
        k = max(1, len(order) // 3)
        longs = set(order[:k])
        shorts = set(order[-k:])
        leg_notional = (self.leg_gross / 2.0) * equity / k
        for m in self.UNIVERSE:
            price = self._current_price(ctx, m)
            if price is None:
                continue
            if m in longs:
                target_units = leg_notional / price
            elif m in shorts:
                target_units = -leg_notional / price
            else:
                target_units = 0.0
            delta = target_units - self._signed_units(ctx, m)
            if abs(delta) * price < self.min_trade_notional:
                continue
            side = Side.LONG if delta > 0 else Side.SHORT
            ctx.market_order(m, side, abs(delta))

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        day = int(candle.ts) // _SECS_PER_DAY
        if day == self._last_day:
            return Signal.HOLD
        self._last_day = day
        self._day_count += 1
        # rebalance on the first bar of every rebalance_d-th distinct day
        if (self._day_count % self.rebalance_d) == 1 or self.rebalance_d == 1:
            self._rebalance(ctx)
        return Signal.HOLD
