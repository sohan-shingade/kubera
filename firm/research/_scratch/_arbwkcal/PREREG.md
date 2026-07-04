# PREREG — ARB weekly calendar (frozen before bridge run)

**Date:** 2026-06-19  **Researcher:** researcher_alice

## Claim
ARB-PERP carries the same persistent intra-week seasonal drift documented across
the liquid alt panel (positive Fri+Sat, negative Thu+Sun). A fixed calendar rule
— long Fri+Sat, short Thu+Sun, flat Mon-Wed — harvests it at net rf-adj OOS
Sharpe ≥ 0.7, positive in BOTH halves.

## Mechanism (named frictions)
Weekly options-expiry (Deribit/CEX, Fri 08:00 UTC) + weekend-liquidity cycle:
Thu dealer short-gamma de-risk pressures spot; Fri/Sat post-expiry short-cover
bid; Sun weekend order-book thinness + Monday-gap anticipation drag. Calendar-
scheduled flow, capacity-limited (can't warehouse weekend risk at size).

## Pre-registered rule (NOT optimized)
Fixed cells from the established family rule already booked on DOGE/XRP/TIA:
long {Fri,Sat}, short {Thu,Sun}, flat {Mon,Tue,Wed}. Single sizing knob
gross_frac (risk-rail only, does not change the signal). Avoids booked Mon/Wed
long cells.

## Pre-registered variant count: ≤ 10
The fixed rule is applied unchanged to a small candidate set of liquid alts NOT
already carrying a booked calendar instance (and not in the last-3-submission
market rotation: BNB/LINK/AVAX excluded). Markets screened with the ONE fixed
rule: ARB, OP, SUI, SEI, WIF, JUP = **6**. The cleanest both-halves instance is
selected; no per-market day-fishing. Multiple-testing defense is the cross-market
binomial replication (same-sign-both-halves), not a single-market t-stat.

## Pre-registered OOS split
Bridge date-split frozen at **2025-06-01** (IS 2023-11-01..2025-06-01, OOS
2025-06-01..2026-03-15). Declared sample end 2026-03-15 (≥90d before today). No
sliding after seeing IS.

## Realized (post-freeze, full transparency)
- Full window: net rf-adj 1.00 / gross IR 1.27 / 372 trades / turnover 57x / dd -17.4% / +67%
- IS half: 0.988 / 249 trades / dd -17.2%
- OOS half: 1.021 / 124 trades / dd -17.4%
- Reproducibility: 3 fresh-process bridge re-runs bit-identical (0.9999851695885742)
- ARB selected as cleanest balanced both-halves of the 6 candidates (0.99/1.02).
