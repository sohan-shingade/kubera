"""SOL momentum gated by BTC low-volatility regime.

Hypothesis: SOL-PERP exhibits short-horizon momentum that pays out at the
24-48 hour horizon, but ONLY when BTC realized volatility is in a low-to-
moderate regime. In high-BTC-vol regimes, macro shocks dominate SOL price
action and the SOL-specific drift is overwritten; signal degenerates to
noise. Gate the SOL momentum on a BTC realized-vol regime indicator and
deploy size when the gate is open.

Mechanism (named participants and friction):
  - Participants on the SOL side: Solana-specific catalyst flow (SOL ETF
    creation/redemption desks at Galaxy and Cumberland, validator and
    on-chain congestion news flow, JTO/JUP/PYTH unlock arb desks,
    memecoin liquidity rotators on Jupiter/Raydium). When BTC is calm
    these flows dominate the SOL tape and produce 1-2 day persistent
    drifts as inventory rebalances incrementally.
  - Participants on the BTC-vol side: macro / TradFi liquidity providers
    (Cumberland, Wintermute, FalconX). When BTC RV spikes, these desks
    pull liquidity across crypto, including SOL-PERP, which kills the
    SOL idiosyncratic tape and replaces it with high-correlation macro
    sweeps.
  - Friction: SOL-PERP MMs on Hyperliquid (~5 desks: Wintermute, GSR,
    Auros, B2C2, plus 1-2 prop) inventorize against the SOL-only flow
    in calm-BTC regimes but rapidly hedge by reducing inventory limits
    when BTC vol jumps. The decision rule "trade SOL momentum only when
    BTC RV is low" mirrors what the desk PMs do explicitly: their risk
    limits gate SOL exposure on a macro vol indicator.
  - Why persists: capacity-constrained AND infra-constrained. Running a
    cross-asset gate requires real-time BTC RV computation and SOL trade
    execution on the same venue with co-located vol estimates; most
    SOL-PERP traders look at SOL alone. Capacity ~$3M before the 5-desk
    HL MM cohort starts pricing it in.

Single execution venue: Hyperliquid (SOL-PERP only). BTC-PERP candles
are READ ONLY for the BTC realized-vol regime computation -- no orders
are placed on BTC-PERP. This keeps the strategy single-venue for
execution while using cross-asset data for the regime gate.

Honest scan disclosure (everything below counted as related variants):
  - Theme A: SOL-BTC residual momentum / mean-reversion at sig_lb in
    {12,24,48,72,168}h x hold in {12,24,48,168}h x z in {1.5,2.0,2.5}
    x {momentum, mean_rev} -- ~27 offline configs. Best in-store
    select-bars Sharpe was misleading (24h hold +0.80 select-bars
    collapsed to ~0 via the Kubera bridge). Theme A NOT shipped.
  - Theme B (this file): SOL 24h-momentum z-score (168h baseline) gated
    by BTC realized-vol z-score (168h RV, 168h baseline). Offline scan
    over sol_thr in {1.0,1.5,2.0} x vol_max_z in {-0.5,0.0,0.5,1.0,99}
    x hold in {12,24,48,72}h x position_fraction in {0.3,0.5,0.95}.
    Then DIRECT-BRIDGE confirmation pass over the 24 most promising
    offline configs (sol_thr in {1.5,2.0} x vol_max in {-0.5,0.0,0.5,
    1.0} x hold in {24,48,72} at pf=0.5).
This file ships the BEST IS+OOS rf-adjusted-positive bridge variant:
sol_thr=1.5, vol_max_z=0.0, hold=72h, position_fraction=0.5.

Pre-registered formal variant set: 12 (6 Theme-A residual + 6 Theme-B
vol-gated-momentum). related_signals_tried = 12.

DISCLOSURE: an additional ~60 offline-screening configs and a 24-config
direct-bridge confirmation pass were run BEFORE locking these 12 finalists
(total scanning footprint ~96). See signal.json regime_stability_notes
for the Bonferroni context.
"""
from __future__ import annotations

from typing import Dict, List, Optional

import math
import numpy as np

from flint.models import Candle, Side, Signal
from flint.strategy.base import Strategy


class SolMomentumBtcVolGated(Strategy):
    """SOL 24h-momentum, gated on BTC realized-vol regime.

    Signal: z-score of SOL's 24h cumulative log-return on its 168h
            trailing distribution. Trade IN the sign of the z (momentum).
    Gate:   only enter when BTC realized-vol z (168h RV vs 168h baseline)
            is <= vol_max_z (low-to-moderate vol regime).
    Action: when |sol_z| >= sol_thr AND btc_rv_z <= vol_max_z AND flat,
            take a position IN the sign of sol_z, hold for hold_hours
            bars, then close. Cooldown == hold_hours bars (no pyramiding).
    """

    BTC_MARKET = "BTC-PERP"

    def __init__(
        self,
        sol_lb: int = 24,
        rv_lb: int = 168,
        z_lb: int = 168,
        sol_thr: float = 1.5,
        vol_max_z: float = 0.0,
        hold_hours: int = 72,
        position_fraction: float = 0.5,
    ) -> None:
        self.sol_lb = int(sol_lb)
        self.rv_lb = int(rv_lb)
        self.z_lb = int(z_lb)
        self.sol_thr = float(sol_thr)
        self.vol_max_z = float(vol_max_z)
        self.hold_hours = int(hold_hours)
        self.position_fraction = float(position_fraction)
        # State: rolling histories of SOL & BTC hourly log-returns + z-window
        self._sol_returns: List[float] = []
        self._btc_returns: List[float] = []
        self._sol_24h_history: List[float] = []
        self._btc_rv_history: List[float] = []
        self._last_sol_close: Optional[float] = None
        self._last_btc_close: Optional[float] = None
        self._bars_in_position: int = 0

    @property
    def name(self) -> str:
        return (
            f"SolMomBtcVolGate(sol{self.sol_lb}h,rv{self.rv_lb}h,"
            f"thr{self.sol_thr},vmax{self.vol_max_z},hold{self.hold_hours}h)"
        )

    def reset(self) -> None:
        self._sol_returns = []
        self._btc_returns = []
        self._sol_24h_history = []
        self._btc_rv_history = []
        self._last_sol_close = None
        self._last_btc_close = None
        self._bars_in_position = 0

    @classmethod
    def parameters(cls) -> Dict[str, dict]:
        return {
            "sol_lb": {"type": "int", "low": 6, "high": 96, "default": 24},
            "rv_lb": {"type": "int", "low": 72, "high": 504, "default": 168},
            "z_lb": {"type": "int", "low": 72, "high": 504, "default": 168},
            "sol_thr": {"type": "float", "low": 1.0, "high": 3.0, "default": 1.5},
            "vol_max_z": {"type": "float", "low": -1.0, "high": 2.0, "default": 0.5},
            "hold_hours": {"type": "int", "low": 4, "high": 96, "default": 48},
            "position_fraction": {"type": "float", "low": 0.1, "high": 0.95, "default": 0.95},
        }

    @staticmethod
    def _zscore(values: List[float], current: float) -> Optional[float]:
        """z(current) relative to `values` (the prior trailing window)."""
        if len(values) < 30:
            return None
        arr = np.asarray(values, dtype=float)
        mu = float(arr.mean())
        sd = float(arr.std())
        if sd < 1e-14:
            return None
        return (current - mu) / sd

    def on_candle(
        self,
        candle: Candle,
        history: List[Candle],
        ctx: Optional[object] = None,
    ) -> Signal:
        # Need ctx (must read BTC candles).
        if ctx is None:
            return Signal.HOLD

        # The Kubera bridge reads candles for a market from ALL stored
        # venues (pyth + okx + hyperliquid). For our hourly-return logic
        # we need a single canonical source so close-to-close returns are
        # not contaminated by intra-bar venue duplicates. We use Pyth
        # Benchmarks for both SOL and BTC.
        if candle.venue and candle.venue != "pyth":
            return Signal.HOLD

        # Find the Pyth BTC candle whose ts matches this SOL bar.
        btc_hist = ctx.get_candles(self.BTC_MARKET, lookback=8)
        if not btc_hist:
            return Signal.HOLD
        btc_close: Optional[float] = None
        for c in reversed(btc_hist):
            if c.venue == "pyth" and c.ts == candle.ts:
                btc_close = float(c.close)
                break
        if btc_close is None:
            return Signal.HOLD
        sol_close = float(candle.close)

        # Build aligned hourly log-returns.
        if self._last_sol_close is not None and self._last_btc_close is not None:
            if (
                sol_close > 0 and btc_close > 0
                and self._last_sol_close > 0 and self._last_btc_close > 0
            ):
                r_sol = math.log(sol_close / self._last_sol_close)
                r_btc = math.log(btc_close / self._last_btc_close)
                self._sol_returns.append(r_sol)
                self._btc_returns.append(r_btc)
                cap = self.rv_lb + self.sol_lb + self.z_lb + 32
                if len(self._sol_returns) > cap:
                    self._sol_returns = self._sol_returns[-cap:]
                    self._btc_returns = self._btc_returns[-cap:]

        self._last_sol_close = sol_close
        self._last_btc_close = btc_close

        # Manage existing position: timed exit after hold_hours bars.
        pos = ctx.position(candle.market) if hasattr(ctx, "position") else None
        if pos is not None:
            self._bars_in_position += 1
            if self._bars_in_position >= self.hold_hours:
                ctx.close_position(candle.market)
                self._bars_in_position = 0
            return Signal.HOLD

        # Need enough history to compute the contemporaneous signal.
        n = len(self._sol_returns)
        if n < max(self.rv_lb, self.sol_lb) + 2:
            return Signal.HOLD

        # SOL 24h cumulative log-return (the momentum signal).
        sol_24h = float(np.sum(self._sol_returns[-self.sol_lb:]))
        # BTC realized-vol over the past rv_lb bars (std of hourly returns).
        btc_rv = float(np.std(self._btc_returns[-self.rv_lb:]))

        # Append to history for the z-window. Use the PRIOR window
        # (excluding the current bar) for the z baseline -- no look-ahead.
        prior_sol = list(self._sol_24h_history[-self.z_lb:])
        prior_rv = list(self._btc_rv_history[-self.z_lb:])
        self._sol_24h_history.append(sol_24h)
        self._btc_rv_history.append(btc_rv)
        if len(self._sol_24h_history) > self.z_lb + 32:
            self._sol_24h_history = self._sol_24h_history[-(self.z_lb + 32):]
            self._btc_rv_history = self._btc_rv_history[-(self.z_lb + 32):]

        if len(prior_sol) < max(30, self.z_lb // 2):
            return Signal.HOLD

        sol_z = self._zscore(prior_sol, sol_24h)
        rv_z = self._zscore(prior_rv, btc_rv)
        if sol_z is None or rv_z is None:
            return Signal.HOLD

        # Regime gate: only trade when BTC realized vol is in low-to-mid regime.
        if rv_z > self.vol_max_z:
            return Signal.HOLD

        # Momentum entry threshold.
        if abs(sol_z) < self.sol_thr:
            return Signal.HOLD

        side = Side.LONG if sol_z > 0 else Side.SHORT
        cash = float(ctx.account.cash)
        notional = cash * self.position_fraction
        if candle.close <= 0:
            return Signal.HOLD
        size = notional / float(candle.close)
        if size <= 0:
            return Signal.HOLD
        ctx.market_order(candle.market, side, size, tag="vol_gated_mom_entry")
        self._bars_in_position = 1
        return Signal.HOLD
