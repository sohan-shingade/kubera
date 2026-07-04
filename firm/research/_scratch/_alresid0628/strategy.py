"""Daily cross-asset residual reversion on a single alt perp (BTC factor).

The idiosyncratic part of an alt's return -- what's left after subtracting its
rolling beta to BTC -- overshoots on name-specific flow (a basis desk unwinding
inventory, a token-unlock sale, an exchange-listing pump, a liquidation pocket in
a thin alt book) and mean-reverts over the following day. Once per day at 00:00
UTC we estimate the alt's rolling beta to BTC over BETA_LB hours, form the
residual return series res = r_alt - beta*r_btc, standardize the recent
SIG_WIN-hour residual sum to a z-score, and set the alt position to a fixed
fraction of equity proportional to -z (fade the recent idiosyncratic move):
flatten, then re-open clean to the target. Acting on a slow daily clock with a
flatten-and-reopen-to-fixed-fraction sizing caps exposure to GROSS*equity, resets
daily (no accumulation, no runaway leg), and keeps capital continuously deployed.

Single execution leg: the alt, on Hyperliquid. BTC-PERP is a DATA market only
(used to compute beta). Deterministic integer clock, fixed windows, rank-free
-> bit-reproducible fills.
"""

from typing import List, Optional, Tuple
import math

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBtcResidualReversion(Strategy):
    """Daily fixed-fraction fade of an alt's standardized BTC-beta residual."""

    FACTOR = "BTC-PERP"

    def __init__(
        self,
        market: str = "LINK-PERP",
        beta_lb: int = 168,
        sig_win: int = 24,
        z_scale: float = 1.5,
        gross: float = 0.50,
        entry_hour: int = 0,
    ):
        self.market = market
        self.beta_lb = beta_lb
        self.sig_win = sig_win
        self.z_scale = z_scale
        self.gross = gross
        self.entry_hour = entry_hour
        self._pos = 0  # -1/0/+1 current direction

    @property
    def name(self) -> str:
        return (
            f"AltBtcResidualReversion({self.market.split('-')[0]},"
            f"bL{self.beta_lb},sw{self.sig_win},zs{self.z_scale:.1f},g{self.gross:.2f})"
        )

    def reset(self) -> None:
        self._pos = 0

    @staticmethod
    def _hour(ts: int) -> int:
        return (ts // 3600) % 24

    @staticmethod
    def _log_returns(closes: List[float]) -> List[float]:
        out = []
        for i in range(1, len(closes)):
            p0, p1 = closes[i - 1], closes[i]
            out.append(math.log(p1 / p0) if (p0 > 0 and p1 > 0) else 0.0)
        return out

    def _z_and_beta(self, ctx) -> Optional[Tuple[float, float]]:
        need = self.beta_lb + self.sig_win + 2
        alt = ctx.get_candles(self.market, need)
        btc = ctx.get_candles(self.FACTOR, need)
        if len(alt) < need or len(btc) < need:
            return None
        n = min(len(alt), len(btc))
        r_alt = self._log_returns([c.close for c in alt[-n:]])
        r_btc = self._log_returns([c.close for c in btc[-n:]])
        if len(r_alt) < self.beta_lb + self.sig_win:
            return None
        ra = r_alt[-self.beta_lb:]
        rb = r_btc[-self.beta_lb:]
        mb = sum(rb) / len(rb)
        ma = sum(ra) / len(ra)
        var_b = sum((x - mb) ** 2 for x in rb) / len(rb)
        if var_b <= 1e-12:
            return None
        cov = sum((ra[i] - ma) * (rb[i] - mb) for i in range(len(rb))) / len(rb)
        beta = cov / var_b
        res = [ra[i] - beta * rb[i] for i in range(len(rb))]
        mr = sum(res) / len(res)
        sd = math.sqrt(sum((x - mr) ** 2 for x in res) / len(res))
        if sd <= 1e-12:
            return None
        recent = sum(res[-self.sig_win:])
        z = recent / (sd * math.sqrt(self.sig_win))
        return z, beta

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        if self._hour(candle.ts) != self.entry_hour:
            return Signal.HOLD

        zb = self._z_and_beta(ctx)
        if zb is None:
            return Signal.HOLD
        z, _ = zb

        frac = max(-1.0, min(1.0, -z / self.z_scale))   # fade the residual
        desired = 0
        if frac > 1e-6:
            desired = 1
        elif frac < -1e-6:
            desired = -1

        # flatten then re-open clean to the target fraction
        if self._pos != 0:
            ctx.close_position(self.market)
            self._pos = 0
        if desired == 0:
            return Signal.HOLD

        eq = ctx.account.equity
        if eq <= 0:
            return Signal.HOLD
        ap = candle.close
        if ap <= 0:
            return Signal.HOLD
        size = abs(frac) * self.gross * eq / ap
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(self.market, Side.LONG if desired > 0 else Side.SHORT, size)
        self._pos = desired
        return Signal.HOLD
