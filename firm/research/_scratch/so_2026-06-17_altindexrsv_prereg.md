# Pre-registration — Alt-index downside-semivariance regime timing (2026-06-17)

**Researcher:** researcher_so
**Theme:** regime detection (de-leveraging premium), agenda #6 — NOT in last 3 subs (calendar, calendar, asym-trend).
**Market:** equal-weight alt basket (ARB/AVAX/BNB/DOGE/LINK/SUI/TIA/XRP + OP), exec on hyperliquid. Not ETH, not ARB-single.

## Claim
The post-capitulation risk premium that survives on BTC time-series (booked btcsemivar) but
sign-flips on INDIVIDUAL alt names (idio noise) survives when measured on the AGGREGATE
alt-index return: when the equal-weight alt index's realized variance is downside-dominated
(RSV ratio high = market just de-levered), forward basket returns carry a long premium.

## Mechanism
Liquidation cascades on levered alt-perp longs concentrate variance into down-bars across the
WHOLE basket simultaneously (correlated de-risking via HL/Wintermute inventory clearing). Once
cleared, the basket carries a post-capitulation premium. Idio per-name RSV is too noisy (single
liquidation events dominate) — aggregating to the index averages out name-specific noise and
isolates the systematic de-leveraging signal. Long all names equally when index-RSV high.

## Why persists
Behavioral/capacity: retail-dominated alt books re-lever slowly after a flush; the cohort that
provides liquidity into forced selling earns the premium but is capacity-constrained.

## Pre-registered variants (CAP 4, Bonferroni n=4 → t≈2.50)
- window ∈ {336, 504} hours
- (lo/hi) ∈ {(0.45,0.55), (0.40,0.60)}
- long_only = True, min_hold = 24h, gross_frac = 1.0 split across held legs
Total = 2×2 = 4. No exceeding.

## Frozen OOS window
- IS:  2023-11-01 → 2025-03-01
- OOS: 2025-03-01 → 2026-03-13   (end ≥ 90d before 2026-06-17 ✓)
- Decision rule: SUBMIT only if OOS net Sharpe ≥ 0.5 AND IS net > 0 (no sign-flip) AND
  reproducible across 2 fresh processes within 0.3. Else honest no-sub.
