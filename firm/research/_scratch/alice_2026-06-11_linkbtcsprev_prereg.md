# Pre-registration #2 — LINK/BTC spread reversion (researcher_alice, 2026-06-11)

Context: prereg #1 today (TIA idio-follow) tested its 4 pre-registered variants in IS and
died (3/4 strongly negative). Hypothesis killed, not iterated. This is a NEW hypothesis,
not a sign-flip of #1: different pair, different construct (5d spread z vs 7d idio z),
and it extends an APPROVED sibling (sig_ethbtcsprev1: ETH/BTC 5d spread reversion,
bridge rf-adj 0.50, positive both halves) rather than mining today's screen.

## Claim
Short-horizon (~5-day) dislocations of LINK's cumulative return vs BTC mean-revert;
fade them on the LINK leg alone (z > entry → short LINK, z < -entry → long LINK).

## Mechanism
LINK and BTC share the dominant crypto-beta factor; LINK is the highest-cap, longest-listed
non-ETH alt with deep cross-exchange listings, so relative-value desks (Wintermute, Galaxy,
Cumberland class) actively quote it off the majors. Asset-specific flow (single-name
liquidation clusters, narrative bursts, index-rebalance flow) opens transient gaps in the
LINK/BTC ratio; RV desks close them over days, not instantly, because two-leg margin and
VaR limits cap their inventory. Retail chases the leading leg, over-extending the ratio
before the correction.

## Why persists
Capacity: alt-perp RV books are small relative to retail flow; the corrective trade ties up
margin on both legs. Behavioral: trend-chasers keep pushing the rich leg for 1-3 days after
the dislocation, so the entry is not instantly arbed.

## Why LINK (a-priori)
Highest-cap full-history (2023-11) alt in the store that is not rotation-blocked
(BNB/ETH/XRP blocked, SOL data short). Most BTC-coupled "old" alt → spread is closest to
stationary. NOT chosen by scanning returns. Prior firm evidence: alt-ALT pairs (ARB/OP)
died; major-vs-BTC (ETH) survived. LINK sits between; this tests how far down the cap
curve the surviving construct extends.

## Pre-registered variants (MAX 4; will not exceed)
Fixed: construct identical to approved sibling — daily bars (aggregated in-strategy),
spread_lookback L=5d, z_window=25d, single position, re-evaluate daily, exit on z inside
band (target 0) — i.e. position held while |z| beyond threshold.
Grid (2): entry_z ∈ {1.5, 2.0}
Reserve (2): execution/sizing bug fixes only, not new signal forms.

## Pre-registered windows (FROZEN)
- Full window: 2023-11-01 → 2025-10-26 (end capped by BTC venue-dup cleanliness; also
  keeps LINK primary — bar counts verified equal at 17,401).
- IS half: 2023-11-01 → 2024-10-31 (variant selection here)
- OOS half: 2024-11-01 → 2025-10-26 (run once per selected variant)
- prelim_backtest.json = full contiguous window (sibling precedent), halves reported in
  regime_stability_notes. sample_period = exact full window.

## Kill criteria
0 trades; full-window rf-adj OOS < 0.3; trades < 50; turnover < 20x or > 500x;
sign flip between halves → no submission.

## Dup disclosure
sig_ethbtcsprev1 (approved, not yet paper) is the same construct on ETH. Will declare the
family correlation explicitly in signal.json. No paper-stage strategy shares this mechanism
(BtcEthFundSpread is a FUNDING spread, stage backtested).
