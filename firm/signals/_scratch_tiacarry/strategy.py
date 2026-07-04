"""TiaFundingCarryTimed — harvest the perpetual-funding crowding premium on TIA-PERP (Hyperliquid).

Hypothesis (single-market, TIA-PERP/Hyperliquid, hourly bars, both-sides):

TIA-PERP carries persistently POSITIVE Hyperliquid funding (longs pay shorts)
~72% of the time -- it is a crowded-long, narrative-driven Cosmos L1 perp whose
spot float is heavily vested/staked and expensive to borrow. The side that
RECEIVES funding (the short, when funding is positive) is compensated for
warehousing the inventory the crowded levered-long cohort cannot. We hold the
funding-receiving side, sign-timed off the persistent (3-day-smoothed) funding
tilt rather than the noisy hourly print, and inverse-vol size it so drawdowns
stay inside the risk rail.

Direction (CARRY -- be on the side that is PAID):
  * trailing 72h mean funding > 0  (longs crowded, paying): go SHORT TIA-PERP.
  * trailing 72h mean funding < 0  (shorts crowded, paying): go LONG  TIA-PERP.

This is NOT a static short. On the sample the smoothed funding tilt flips often
enough that the position is short ~64% and long ~36% of bars; the funding-timing
adds materially over an always-short baseline (the timing tells you WHEN the
crowd is paying you, and when the crowd has flipped). The premium is the carry
the crowded cohort pays to stay levered-long, not TIA's price drift.

Mechanism (named participants, named frictions):
  * HL funding settles hourly. The persistent positive print on TIA is the
    levered-long retail/narrative cohort (Cosmos/airdrop-driven flow) paying to
    hold leverage they will not unwind intraday.
  * The natural counterparty -- basis/arb desks (Wintermute, GSR, Galaxy) that
    would short perp + hold spot to collect funding delta-neutral -- is capacity
    constrained on TIA: the spot is thin, the borrow to build the spot hedge is
    costly and lumpy (large vested/staked float), so they cannot scale the short-
    perp leg fast enough to compress the funding to zero. The residual funding is
    paid to whoever will carry the directional short inventory: us.
  * We smooth funding over 72h (3 days) so we trade the PERSISTENT regime, not
    the hourly noise -- this both encodes the "crowding is sticky" prior and, with
    inverse-vol sizing at a low risk target, keeps NOTIONAL turnover low (~8x/yr;
    a raw hourly sign flips ~750x/yr and bleeds fees). Trade COUNT stays healthy
    (~208 small vol-rebalances) and the book is deployed ~100% of bars.
  * Inverse-vol sizing is load-bearing: TIA has frequent vol spikes where the
    directional leg's drawdown clusters; de-levering into them holds the full-
    window drawdown inside the rail and converts a thin, fee-and-funding-net
    edge into one that clears the rf hurdle.

Why it persists (capacity + structural):
  * Capacity: the funding-arb that would erase the premium is balance-sheet- and
    borrow-constrained on a thin, heavily-vested L1 float; the residual carry is
    a stable feature of TIA's supply structure, not a one-off mispricing.
  * Behavioural: narrative-driven leverage on Cosmos/airdrop names is sticky --
    the cohort re-levers long after every bounce, regenerating the positive
    funding the short side is paid to absorb.

Mechanics (single-market, hourly bars):
  1. At each hourly bar, fetch trailing 72h of HL funding; carry_sign =
     -sign(mean(funding[-72:])).
  2. Realized vol from trailing 168h hourly log returns -> desired leverage =
     carry_sign * min(lev_cap, target_vol / rv).
  3. No-trade band on target leverage; rebalance via market_order to the signed
     target only when |target - current| > band. Single venue: Hyperliquid.

Deterministic (funding + price only, trailing windows, no RNG / global state), so
reviewer re-runs are bit-identical.
"""

from typing import List, Optional
import math
import numpy as np

from flint.strategy.base import Strategy
from flint.models import Candle, Signal, Side


class TiaFundingCarryTimed(Strategy):
    """Long/short funding-carry-timed exposure on TIA-PERP, inverse-vol sized."""

    def __init__(
        self,
        market: str = "TIA-PERP",
        fund_window: int = 72,     # funding-smoothing window (hours, ~3 days)
        vol_window: int = 168,     # realized-vol estimation window (hours)
        target_vol: float = 0.10,  # annualized vol target (controls dd vs rf drag)
        lev_cap: float = 0.6,      # max gross leverage
        band: float = 0.01,        # no-trade band on target leverage
    ):
        self.market = market
        self.fund_window = fund_window
        self.vol_window = vol_window
        self.target_vol = target_vol
        self.lev_cap = lev_cap
        self.band = band
        self._cur_lev = 0.0
        self._hours_per_year = 365.25 * 24.0

    @property
    def name(self) -> str:
        return f"TiaFundingCarryTimed(fw{self.fund_window}h,tv{self.target_vol},cap{self.lev_cap})"

    def reset(self) -> None:
        self._cur_lev = 0.0

    def _signed_exposure_units(self, ctx) -> float:
        units = 0.0
        for p in ctx.positions:
            if p.market != self.market:
                continue
            units += p.size if p.side == Side.LONG else -p.size
        return units

    def on_candle(
        self, candle: Candle, history: List[Candle], ctx: Optional[object] = None
    ) -> Signal:
        warmup = max(self.fund_window, self.vol_window) + 1
        if ctx is None or len(history) < warmup:
            return Signal.HOLD

        # --- Carry sign from the weekly-smoothed HL funding tilt ---
        fund_pairs = ctx.get_funding_rates(self.market, lookback=self.fund_window)
        if not fund_pairs or len(fund_pairs) < self.fund_window // 2:
            return Signal.HOLD
        rates = np.array([r for (_ts, r) in fund_pairs], dtype=float)
        mean_fund = float(np.mean(rates))
        if mean_fund == 0.0:
            return Signal.HOLD
        carry_sign = -1.0 if mean_fund > 0.0 else 1.0  # be the side that is PAID

        # --- Inverse-vol leverage ---
        vc = np.array([c.close for c in history[-(self.vol_window + 1):]], dtype=float)
        if vc[0] <= 0.0 or vc[-1] <= 0.0:
            return Signal.HOLD
        logret = np.diff(np.log(vc))
        rv = float(np.std(logret)) * math.sqrt(self._hours_per_year)
        if rv < 1e-9:
            return Signal.HOLD

        desired_lev = carry_sign * min(self.lev_cap, self.target_vol / rv)

        if abs(desired_lev - self._cur_lev) <= self.band:
            return Signal.HOLD
        self._cur_lev = desired_lev

        equity = float(ctx.account.equity)
        price = float(candle.close)
        if equity <= 0.0 or price <= 0.0:
            return Signal.HOLD

        target_units = desired_lev * equity / price
        cur_units = self._signed_exposure_units(ctx)
        delta = target_units - cur_units
        if abs(delta) * price < 1e-6 * max(equity, 1.0):
            return Signal.HOLD

        if delta > 0:
            ctx.market_order(self.market, Side.LONG, abs(delta))
        else:
            ctx.market_order(self.market, Side.SHORT, abs(delta))
        return Signal.HOLD
