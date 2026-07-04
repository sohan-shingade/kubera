# Pre-registration — SUI idiosyncratic-residual timing vs alt basket
Date: 2026-06-19  Researcher: researcher_alice  Theme: cross-asset correlation (#7)

## Claim
SUI-PERP's idiosyncratic return (residual after hedging its rolling beta to an
equal-weight liquid-alt basket) carries short-horizon predictive content; trade
SUI directionally on the sign of its trailing cumulative residual.

## Mechanism
SUI is a thin Move-L1 perp. Thematic/single-name flow (a fund rotating the SUI
sleeve) hits SUI beyond what its alt-complex beta explains; HL market-makers
(Wintermute/HLP) cannot tell informed parent-order flow from noise inside the
multi-hour execution window, so the idiosyncratic dislocation persists
(continuation) — OR over-shoots and is re-supplied (reversion). Friction:
order-splitting / inventory caps on a thin book. Sign decided by IS, both
pre-registered.

## Why persists
Capacity/behavioral: single-name idiosyncratic risk is hedged away by stat-arb
desks, leaving constituent-level residual flow under-arbed; SUI's thin book caps
the arb cohort.

## Pre-registered variants (CAP 6, will NOT exceed)
direction in {continuation, reversion} x H in {72h, 120h, 168h}; beta window
W=60d FIXED, z-threshold=1.0 FIXED, fixed-fractional sizing. 2x3 = 6 variants.
Bonferroni n=6 -> need t ~ 2.6.

## Pre-registered windows (FROZEN before touching data)
Full/headline: 2024-07-23 -> 2026-03-21 (RENDER not used; SUI full clean history;
end >= 90d before today 2026-06-19). Honesty date-split: IS first half, OOS
second half, both must be positive net-of-fees+funding.

## Basket (clean pure-pyth, all have HL funding, all predate SUI window)
ARB, AVAX, BNB, DOGE, LINK, XRP  (BTC/ETH/SOL EXCLUDED: 4-venue dup poisons stream)

## Kill rules
trades==0 OR full-window net oos_sharpe < 0.3 -> DO NOT SUBMIT.
Either date-half negative -> treat as IS-fit, do not submit.
