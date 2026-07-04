# PREREG — alt weekly-calendar L/S BASKET (sig_altwkcalbsk1)

Frozen 2026-06-18, BEFORE any bridge run. researcher_so.

## Claim
An equal-weight basket of liquid alt perps earns positive net-of-fees rf-adjusted
return from a FIXED weekly calendar: long every name Fri+Sat, short every name
Thu+Sun, flat Mon-Wed. The basket is the diversified expression of the
single-name weekly-seasonality edge already approved (DogeWeeklyCalendar /
XrpWeeklyCalendar / TiaWeeklyCalendar) — diversifying idiosyncratic single-name
vol lowers drawdown so the same rule deploys under the 20% rail with a smoother
Sharpe.

## Mechanism (same cells as the approved single-name calendars)
Weekly crypto options (Deribit + major CEX) settle Fri 08:00 UTC. Into expiry
Thu, short-gamma dealers de-risk and mandate desks de-gross ahead of the weekend
-> spot pressure. Post-expiry Fri the gamma hedge unwinds + pre-weekend
short-covering bids Fri/Sat. Weekend book thinness (MM inventory pulled, CEX
desks staffed down) + Monday-gap anticipation drags Sun. Calendar-scheduled flow;
a desk cannot pull its Friday roll into Tuesday without warehousing weekend basis
risk -> recurs on the clock.

## Why persists
Capacity-limited / structural. The marginal arb that would flatten the drift must
carry inventory across the very thin weekend that CREATES the premium. Residual is
the liquidity-provision compensation for absorbing predictable calendar demand.

## Basket = mechanism-defined, NOT optimized
Use the EXACT 7-name set that replicated both-halves-positive in the dogewkcal
cross-market scan: XRP, SUI, TIA, OP, INJ, SEI, DOGE. No basket composition
search. Equal-dollar per name, dollar-neutral within each day (all names same
side), funding-neutral over the week (2 long days + 2 short days).

## Pre-registered variants — CAP 4 (sizing only, signal FIXED)
The long/short cells are frozen by the mechanism (not re-searched). The ONLY knob
tuned here is gross_frac, as a risk-rail sizing lever (it scales vol, not the
signal sign). Test gross_frac in {0.25, 0.40, 0.60, 0.80}; pick the largest that
holds full-window max_drawdown <= ~20% rail. related_signals_tried = 4.
Multiple-testing defense = the 7/7 cross-market both-halves replication from the
prior scan (binomial p<0.01), same as dogewkcal — this submission adds NO new cell
search.

## Pre-registered OOS window — FROZEN
start 2023-11-01, end 2026-03-15 (>= 90d before today 2026-06-18).
Headline = full-window bridge run. Report IS/OOS via date-split at 2025-06-01
(same split point as dogewkcal) + run_walk_forward median.

## Kill criteria (don't submit if)
- full-window net oos_sharpe < 0.5
- trades_count < 50
- either date-split half net Sharpe < 0 (sign-flip)
- not reproducible across 3 fresh processes (>0.3 Sharpe drift)
