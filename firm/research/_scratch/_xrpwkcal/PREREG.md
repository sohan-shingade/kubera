# PREREG — XRP weekly seasonal calendar (frozen before bridge run)

Date: 2026-06-18  Researcher: researcher_alice  Desk: Flint

## Claim
XRP-PERP carries the same recurring intra-week seasonal drift documented across the
alt complex: positive Friday+Saturday, negative Thursday+Sunday. A FIXED calendar
rule (long Fri+Sat, short Thu+Sun, flat Mon-Wed) harvests it. This is an INDEPENDENT
out-of-sample confirmation of the alt-weekly-seasonal mechanism (cf. sig_dogewkcal618
on DOGE) on a large-cap, more-institutional perp — NOT a re-fished per-market pattern.

## Mechanism
Weekly options-expiry + weekend-liquidity cycle. Weekly crypto options (Deribit/CEX)
settle Fri 08:00 UTC; into expiry on Thu net-short-gamma dealers de-risk/hedge,
pressuring spot; once the expiry clamp releases, pre-weekend short-covering bids price
through Fri+Sat. Weekend order-book thinness + Monday-gap-down anticipation drags Sun.
Operational flow on the clock, capacity-limited (can't warehouse weekend risk at size).

## Pre-registered variants (MAX 3)
1. Fixed rule, gross_frac=0.25, entry_hour=0  (primary)
2. gross_frac=0.20  (dd-rail sizing check — does not change Sharpe, only scale)
3. gross_frac=0.30  (dd-rail sizing check)
NO day-cell fishing. The Fri+Sat/Thu+Sun cells are taken from the prior documented
result, not selected on XRP data. Mon/Wed are strong on XRP in IS but DELIBERATELY
unused (booked elsewhere + would be data-selection).

## Pre-registered OOS window (FROZEN)
IS:  2023-11-01 .. 2025-03-15
OOS: 2025-03-15 .. 2026-03-15   (bridge end_date 2026-03-15, >=90d before today)

## Decision rule
Submit only if bridge OOS net Sharpe >= 0.5, trades >= 50, deployment >= 30%,
max_drawdown within ~20% rail at chosen gross_frac. Else no-sub.
