"""Risk-parity (inverse-volatility) weighted alt-panel betting-against-beta.

Within a 16-name alt-perp panel, rank names by rolling beta of daily returns to
the equal-weight panel factor, long the lowest-beta names / short the highest-
beta names, dollar-neutral, weekly rebalance. Departure from plain equal-dollar
BAB: each name's notional inside its leg is scaled by 1/realized-vol, so the
book is risk-balanced rather than dollar-balanced. This is the Frazzini-Pedersen
(2014) insight applied at the weighting layer — leverage-seeking perp longs crowd
the highest-beta alts (the perp IS the leverage vehicle), so high-beta names are
structurally over-priced vs low-beta names; risk-weighting stops a single
high-vol meme name (BONK/WIF) from dominating the short leg's PnL and tightens
the realized Sharpe. Beta and vol are slow, daily-grid ranks, so fills are
deterministic and the construct is identical under hourly re-runs.
"""

from typing import Dict, List, Optional

import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class AltBabRiskParity(Strategy):
    """Long bottom-K / short top-K alt perps by beta, inverse-vol weighted."""

    MARKETS = [
        "ARB-PERP", "AVAX-PERP", "BNB-PERP", "BONK-PERP", "DOGE-PERP",
        "INJ-PERP", "JUP-PERP", "LINK-PERP", "OP-PERP", "PYTH-PERP",
        "RENDER-PERP", "SEI-PERP", "SUI-PERP", "TIA-PERP", "WIF-PERP", "XRP-PERP",
    ]

    MIN_NAMES = 8

    def __init__(
        self,
        beta_window_days: int = 90,
        rebalance_hours: int = 168,
        n_legs: int = 3,
        gross_frac: float = 0.40,
    ):
        self.beta_window_days = beta_window_days
        self.rebalance_hours = rebalance_hours
        self.n_legs = n_legs
        self.gross_frac = gross_frac
        self._last_rebalance_ts: Optional[int] = None

    @property
    def name(self) -> str:
        return (
            f"AltBabRiskParity(w{self.beta_window_days}d,"
            f"rb{self.rebalance_hours}h,K{self.n_legs},g{self.gross_frac:.2f})"
        )

    def reset(self) -> None:
        self._last_rebalance_ts = None

    def _daily_closes(self, candles: List[Candle]) -> Dict[int, float]:
        out: Dict[int, float] = {}
        for c in candles:
            out[c.ts // 86400] = c.close
        return out

    def _panel_stats(self, ctx, current_day: int):
        """Return (betas, vols) dicts keyed by name, or (None, None)."""
        need_days = self.beta_window_days + 1
        grid = list(range(current_day - need_days, current_day))
        lookback_hours = (need_days + 10) * 24

        names: List[str] = []
        closes: List[List[float]] = []
        for m in self.MARKETS:
            candles = ctx.get_candles(m, lookback=lookback_hours)
            if not candles:
                continue
            dc = self._daily_closes(candles)
            if any(d not in dc for d in grid):
                continue
            row = [dc[d] for d in grid]
            if any(p <= 0 for p in row):
                continue
            names.append(m)
            closes.append(row)

        if len(names) < self.MIN_NAMES:
            return None, None

        rets = np.diff(np.log(np.array(closes, dtype=float)), axis=1)  # N x T
        idx = rets.mean(axis=0)
        idx_c = idx - idx.mean()
        var_idx = float(np.dot(idx_c, idx_c))
        if var_idx <= 0.0:
            return None, None
        betas, vols = {}, {}
        for i, m in enumerate(names):
            r_c = rets[i] - rets[i].mean()
            betas[m] = float(np.dot(r_c, idx_c) / var_idx)
            vols[m] = float(np.std(rets[i]))
        return betas, vols

    def _latest_price(self, ctx, market: str) -> Optional[float]:
        candles = ctx.get_candles(market, lookback=1)
        if not candles:
            return None
        return candles[-1].close

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        if ctx is None:
            return Signal.HOLD
        ts = candle.ts
        if (
            self._last_rebalance_ts is not None
            and ts - self._last_rebalance_ts < self.rebalance_hours * 3600
        ):
            return Signal.HOLD

        betas, vols = self._panel_stats(ctx, current_day=ts // 86400)
        if betas is None:
            return Signal.HOLD

        ranked = sorted(betas, key=betas.get)
        longs = ranked[: self.n_legs]
        shorts = ranked[-self.n_legs:]

        target_side = {m: Side.LONG for m in longs}
        target_side.update({m: Side.SHORT for m in shorts})

        # inverse-vol weights within each leg (normalized per leg)
        def leg_weights(leg: List[str]) -> Dict[str, float]:
            inv = {m: (1.0 / vols[m] if vols.get(m, 0.0) > 0 else 0.0) for m in leg}
            s = sum(inv.values())
            if s <= 0:
                return {m: 1.0 / len(leg) for m in leg}
            return {m: inv[m] / s for m in leg}

        w = {}
        w.update(leg_weights(longs))
        w.update(leg_weights(shorts))

        held = {}
        for pos in list(ctx.positions):
            m = pos.market
            if target_side.get(m) != pos.side:
                ctx.close_position(m)
            else:
                held[m] = pos.side

        equity = ctx.account.equity
        side_notional = self.gross_frac * equity / 2.0  # per leg total
        # close held names too, to resize to new inverse-vol weights
        for m in list(held.keys()):
            ctx.close_position(m)
        for m, side in target_side.items():
            price = self._latest_price(ctx, m)
            notional = side_notional * w.get(m, 0.0)
            if price is None or price <= 0 or notional <= 0:
                continue
            ctx.market_order(m, side, notional / price)

        self._last_rebalance_ts = ts
        return Signal.HOLD
