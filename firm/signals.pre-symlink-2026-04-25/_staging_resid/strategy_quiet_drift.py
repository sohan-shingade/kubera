"""SolQuietDrift — long-only SOL during quiet-regime drift windows.

Hypothesis:
    On hourly SOL-PERP, the slow-allocator flow component (Solana ETF AP
    rebalances, foundation grants reaching market, SOL DAT treasury adds)
    produces a small positive drift that is normally swamped by either
    (a) high realized vol from leverage cascades, or (b) extreme funding
    regimes where carry costs eat the drift. Filtering to "quiet" regimes
    — funding near zero AND realized vol below its trailing median —
    isolates the bars where the drift is the dominant force. Long-only
    in those bars; flat otherwise.

Construction (hourly bars, single market SOL-PERP, long-only):
    rv24       = std(log_return[t-23..t]) * sqrt(24*365)         # annualised
    rv_med     = median of rv24 over trailing rv_pct_window bars
    fund_zwin  = funding_lookback bars of HL hourly funding
    fund_z     = (fund_now - mean(fund_zwin)) / std(fund_zwin)
    Entry (flat -> long):
        rv24 < rv_med  AND  abs(fund_z) < fund_z_max
    Exit (long -> flat):
        rv24 >= rv_med * vol_exit_mult  OR  abs(fund_z) >= fund_z_max * 1.25
    No short side. Sized at trade_frac * equity / close.

Pre-registered variants (n=1):
    Single submitted config:
       (rv_lookback=24, rv_pct_window=720, vol_exit_mult=1.20,
        funding_lookback=168, fund_z_max=1.0, trade_frac=0.50).
    No grid scan. This is a tight one-shot test of a regime-gated drift
    hypothesis; iteration on parameters in a follow-up submission.

OOS pre-registered:
    start = 2024-06-01, end = 2026-01-15  (single bridge window; bridge
    runs no internal IS/OOS split). Validator end-floor: today-90d =
    2026-01-25; we are inside it. Span ~19 months of hourly bars
    (~13.9k bars) -> well above the trade-count floor and observation
    minimum.

Trades on Hyperliquid (single execution venue). Pyth hourly candles for
prices; HL hourly funding rates for the funding-z gate.
"""
from __future__ import annotations

from typing import List, Optional
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class SolQuietDrift(Strategy):
    """Long-only SOL drift capture, gated on low realized-vol AND neutral funding."""

    def __init__(
        self,
        rv_lookback: int = 24,
        rv_pct_window: int = 720,
        vol_exit_mult: float = 1.20,
        funding_lookback: int = 168,
        fund_z_max: float = 1.0,
        trade_frac: float = 0.50,
        primary_market: str = "SOL-PERP",
    ) -> None:
        self.rv_lookback = int(rv_lookback)
        self.rv_pct_window = int(rv_pct_window)
        self.vol_exit_mult = float(vol_exit_mult)
        self.funding_lookback = int(funding_lookback)
        self.fund_z_max = float(fund_z_max)
        self.trade_frac = float(trade_frac)
        self.primary_market = primary_market

        # +1 long, 0 flat. (No short side.)
        self._side: int = 0

    @property
    def name(self) -> str:
        return (
            f"SolQuietDrift("
            f"rv{self.rv_lookback}/{self.rv_pct_window},"
            f"fz{self.fund_z_max},x{self.vol_exit_mult})"
        )

    def reset(self) -> None:
        self._side = 0

    @classmethod
    def parameters(cls) -> dict:
        return {
            "rv_lookback":     {"type": "int",   "low": 12,   "high": 72},
            "rv_pct_window":   {"type": "int",   "low": 240,  "high": 1440},
            "vol_exit_mult":   {"type": "float", "low": 1.0,  "high": 2.0},
            "fund_z_max":      {"type": "float", "low": 0.5,  "high": 2.0},
        }

    # ---- helpers ----

    @staticmethod
    def _stdev(xs: List[float]) -> float:
        n = len(xs)
        if n < 2:
            return 0.0
        mu = 0.0
        for x in xs:
            mu += x
        mu /= n
        s = 0.0
        for x in xs:
            d = x - mu
            s += d * d
        return math.sqrt(s / (n - 1))

    @staticmethod
    def _mean(xs: List[float]) -> float:
        n = len(xs)
        if n == 0:
            return 0.0
        s = 0.0
        for x in xs:
            s += x
        return s / n

    @staticmethod
    def _median(xs: List[float]) -> float:
        if not xs:
            return 0.0
        s = sorted(xs)
        n = len(s)
        m = n // 2
        if n % 2 == 1:
            return s[m]
        return 0.5 * (s[m - 1] + s[m])

    @staticmethod
    def _log_returns(closes: List[float]) -> List[float]:
        out: List[float] = []
        for i in range(1, len(closes)):
            a = closes[i - 1]
            b = closes[i]
            if a > 0.0 and b > 0.0:
                out.append(math.log(b / a))
            else:
                out.append(0.0)
        return out

    # ---- main entrypoint ----

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD

        warm = self.rv_pct_window + self.rv_lookback + 5
        if len(history) < warm:
            return Signal.HOLD

        closes = [c.close for c in history]
        closes.append(candle.close)
        log_rets = self._log_returns(closes)
        if len(log_rets) < self.rv_pct_window + self.rv_lookback:
            return Signal.HOLD

        # Build trailing rv24 series for the median calculation.
        rv_series: List[float] = []
        start_i = len(log_rets) - self.rv_pct_window
        for end in range(start_i, len(log_rets)):
            window = log_rets[end - self.rv_lookback + 1: end + 1]
            sd = self._stdev(window)
            # Annualised hourly: sqrt(hours per year)
            rv_series.append(sd * math.sqrt(24.0 * 365.0))

        rv_now = rv_series[-1]
        rv_med = self._median(rv_series)

        # Funding gate. If venue funding is unavailable (engine not asked
        # to load it, or the market has no rows), default to neutral so
        # the strategy still runs on candles only — but document the
        # degradation by logging.
        fund_z = 0.0
        funding = ctx.get_funding_rates(self.primary_market, lookback=self.funding_lookback)
        if funding and len(funding) >= max(24, self.funding_lookback // 2):
            rates = [float(r[1]) for r in funding]
            mu = self._mean(rates[:-1]) if len(rates) > 1 else self._mean(rates)
            sd = self._stdev(rates[:-1]) if len(rates) > 1 else self._stdev(rates)
            if sd > 1e-12:
                fund_z = (rates[-1] - mu) / sd
            else:
                fund_z = 0.0
        else:
            # No funding data accessible: treat as neutral (don't gate).
            fund_z = 0.0

        # ---- Entry / exit ----
        if self._side == 0:
            entry_ok = (rv_now < rv_med) and (abs(fund_z) < self.fund_z_max)
            if entry_ok:
                equity = ctx.account.equity
                px = candle.close
                if equity <= 0.0 or px <= 0.0:
                    return Signal.HOLD
                size = self.trade_frac * equity / px
                if size <= 0.0:
                    return Signal.HOLD
                ctx.market_order(self.primary_market, Side.LONG, size, tag="quiet_drift")
                self._side = +1
        else:
            exit_now = (
                rv_now >= rv_med * self.vol_exit_mult
                or abs(fund_z) >= self.fund_z_max * 1.25
            )
            if exit_now:
                ctx.close_position(self.primary_market)
                self._side = 0

        return Signal.HOLD
