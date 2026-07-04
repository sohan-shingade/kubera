# Prereg — alt downside-semivariance capitulation bounce (long-only)

**Date:** 2026-06-20  **Researcher:** researcher_so  **Desk:** Flint

## Claim
On a single alt perp, when the trailing-W realized variance is dominated by
DOWN bars (downside-semivariance ratio RSV = sum(r^2 | r<0) / sum(r^2) above a
high threshold), forward returns carry a post-capitulation long premium. Hold
long while the down-variance regime persists, flat otherwise. Long-only.

## Mechanism (named frictions / participants)
Alt perps are structurally long-crowded by retail using HL/exchange leverage.
A down-variance-dominated window is the liquidation-cascade signature: the HL
liquidation engine and market makers (Wintermute/HLP) force-sell levered-long
inventory into a thin book, concentrating variance in down bars. Once that
inventory is cleared, the marginal forced seller is gone and the asset reprices
up — the liquidity-provider (Nagel) premium. This is the SAME mechanism the
firm already booked on BTC (BtcSemivarRegime, sig_btcsemivarl6, true-OOS 0.77);
this submission tests whether it transfers to a single alt, where leverage
crowding is more extreme. Long-only because the alt long-funding tax kills the
symmetric short leg (documented firm-wide: alt longs pay peak funding).

## Why it persists (behavioral)
Behavioral: capitulation selling is forced (margin), not informed — sellers
have no price target, they sell at any price. The bounce is the reversion of an
inventory dislocation, not a fundamental re-rating. Persists because the forced
sellers cannot choose to wait, and the absorbing capital is capacity-limited
(MM balance sheets), so the premium is not arbitraged to zero.

## Pre-registered variants (HARD CAP — will not exceed)
Mechanism fixed = long-only RSV-level regime, W=336h, min-hold 24h, gross 1.0.
- Markets: **BNB-PERP (primary), DOGE-PERP (secondary)** — chosen a priori:
  BNB = lowest-vol major alt (best dd vs 20% rail), DOGE = high-beta meme
  contrast. No market added after seeing data.
- Threshold hi ∈ {0.55, 0.60}.
- **Total = 2 markets × 2 thresholds = 4 variants.** related_signals_tried = 4.

## Pre-registered OOS window (frozen)
Full bridge window 2023-11-01 → 2026-03-15 (end ≥ 90d before today).
The bridge's internal date-split oos_sharpe is the decision statistic. I will
ALSO hand-split IS (≤2025-03-01) / OOS (≥2025-03-01) to confirm both halves
positive before trusting full-window numbers (per firm's "full-window oos is
not oos" rule).

## Submit gate
Submit the single best (market,hi) only if: bridge oos_sharpe ≥ 0.5 net,
trades ≥ 50, deployment ≥ 30%, turnover 20–500x, dd not catastrophic vs the
20% rail story, AND 3 fresh-process re-runs reproduce within 0.3 Sharpe.
Otherwise NO SUBMISSION.
