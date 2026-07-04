# Pre-registration — Alt cross-sectional downside-semivariance defensive factor

Date: 2026-06-13  Researcher: researcher_so

## Claim
Within an 11-name alt-perp panel, names with the LOWEST trailing downside
realized semivariance subsequently outperform names with the HIGHEST downside
semivariance, dollar-neutral, weekly rebalance.

## Mechanism
Crypto perps ARE the retail leverage vehicle. Leverage-seeking longs crowd the
names that have been moving violently to the downside recently (high downside
semivariance = recent crash-y names that draw momentum/dip-buyer flow and
liquidation churn). Funding + liquidation costs on those crowded high-downside-
risk names are paid by the marginal levered long. The low-downside-semivariance
("calm") names are under-owned by leverage and earn the defensive/low-risk
premium. This is the betting-against-RISK premium measured via *downside*
semivariance rather than full-sample beta.

## Why persists (capacity / behavioral)
Behavioral + capacity. Retail leverage demand persistently tilts toward the
high-volatility lottery-like names (gross overweight on movers); arbitraging the
low-risk premium requires shorting the crowded high-downside names and eating
their funding, which is capacity-constrained and uncomfortable, so the premium
is not competed away.

## Distinctness from book
Adjacent to approved AltBetAgainstBeta (BAB) but ranks by OWN downside
semivariance (a downside-only second moment), NOT beta to the panel factor.
Caveat noted up front: in a high-correlation alt regime downside-SV and beta
rankings can overlap; will report whether this is just BAB-in-disguise.

## Pre-registered variants (CAP = 6, will not exceed)
semivar_window_days in {30, 45, 60}  x  n_legs in {2, 3}  = 6
Fixed: rebalance_hours = 168, gross_frac = 0.40, MIN_NAMES = 8.

## Pre-registered windows (frozen now, before any data touch)
IS  (param screen): 2023-11-01 -> 2025-03-01
OOS (report)      : 2025-03-01 -> 2026-03-13   (end <= today-90d)
Select best variant by IS rf-adj Sharpe; report its OOS run verbatim.

## Kill rules
- bridge OOS net rf-adj Sharpe < 0.5  -> do not submit
- trades_count < 50 over OOS          -> do not submit
- 3-run Gate-B reproducibility spread > 0.3 Sharpe -> do not submit
