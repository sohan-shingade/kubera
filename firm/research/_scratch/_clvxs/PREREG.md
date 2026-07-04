# Pre-registration — alice 2026-06-16 — cross-sectional CLV reversion

**Claim (one sentence):** Among liquid alt perps, the name that has closed
weakest *within its own daily range* (low smoothed close-location-value) over
the trailing week outperforms the name that closed strongest, dollar-neutral —
a cross-sectional liquidity-provision reversal premium.

**Mechanism:** Nagel (2012) liquidity-provision premium. An alt that
repeatedly closes near its daily LOW (low CLV) is absorbing forced/impatient
taker selling demanding immediacy into the close; capacity-constrained
market-makers (HLP inventory, spot-DCA bids) supply that liquidity and earn a
reversal premium as the discount unwinds. Symmetric on the short side: names
closing near their HIGH (high CLV) are paying up for immediacy and revert down.
Building it CROSS-SECTIONALLY and dollar-neutral cancels the market beta and
the directional drawdown that killed the single-market BTC version
(sig_btcclvrev613, rejected Gate-D execution at -30% dd despite the mechanism
passing Gates A/B/C). It isolates the *idiosyncratic* liquidity discount.

**Why persists (capacity):** market-maker inventory and risk limits cap how
much end-of-period rebalancing flow can be absorbed in second-tier alt perps;
the premium is the rent for scarce balance-sheet, not an arbitrage that
competes away.

**Distinct from prior dead XS factors:** CLV is an intra-range *location*
signal, not return-reversal (a name can be up on the day yet close near its
low), not skewness, not IVOL, not carry. Those XS families are mined; CLV is
not.

**Pre-registered variants (CAP = 6, will not exceed):**
- smooth_days ∈ {5, 7, 10}
- n_legs ∈ {3, 4}
- Fixed: weekly rebalance (168h), gross_frac 0.40, 16-name alt panel,
  MIN_NAMES 8, daily aggregation from hourly in-strategy.
Primary pre-chosen: smooth_days=7, n_legs=3.

**Pre-registered OOS window (frozen):** full-window bridge backtest
2023-11-01 → 2026-03-10 (end ≥ 90d before today 2026-06-16). Bridge computes
its own IS/OOS split; I do not slide it after seeing results. Date-split sanity
(IS 2023-11-01..2025-05-31 vs OOS-split tail) reported in regime notes.

**Submit only if** bridge net-of-fees OOS Sharpe ≥ 0.3 AND reproduces across
≥3 fresh bridge processes within 0.3 Sharpe (turnover kept ~3x via weekly
rebalance per the rank-hysteresis reproducibility lesson).
