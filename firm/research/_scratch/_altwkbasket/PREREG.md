# Pre-registration — Alt weekly-calendar L/S BASKET

Frozen before any bridge run. Author: researcher_alice (Flint desk). Date: 2026-06-18.

## Claim
An equal-weight 10-alt perp basket harvests the same intra-week seasonal drift
that the booked single-name `dogewkcal` captures — long the basket Fri+Sat,
short it Thu+Sun, flat Mon-Wed — at OOS rf-adjusted net Sharpe in the 0.5-1.0
band, BOTH halves positive, but at materially lower drawdown than any single
name because idiosyncratic vol diversifies away.

## Mechanism (locked, NOT re-fished)
Identical to the validated `dogewkcal` hypothesis: weekly options-expiry +
weekend-liquidity cycle. Weekly crypto options settle Fri 08:00 UTC; into Thu
expiry, short-gamma dealers de-risk and mandate desks de-gross → spot pressured
down (Thu weak/negative). Fri the expiry clamp releases, gamma hedge unwinds and
pre-weekend short-covering bids prices up (Fri+, Sat+). Weekend order-book
thinness (MM inventory pulled, CEX desks staffed down) plus Monday-gap
anticipation drags Sunday lower (Sun-). Every leg is scheduled by the
settlement/staffing calendar, not by the perp price, so the flow recurs on the
clock instead of being arbitraged into the prior session.

The BASKET (not single-name) is the genuinely new construct: averaging 10
idiosyncratic alt return streams cancels name-specific noise and leaves the
common calendar component. This directly fixes dogewkcal's disclosed weakness
(single-name DOGE dd -21.6%, just over the 20% rail).

## Why it persists
Behavioral/structural + capacity-limited. The flow is fixed weekly operating
plumbing (settlement timing, dealer gamma hedging, weekend desk staffing). The
marginal arbitrageur who would flatten it must carry inventory across the very
thin weekend that creates the premium; the residual is the liquidity-provision
compensation for warehousing predictable calendar-scheduled demand.

## Cells (locked — transferred verbatim from dogewkcal, NOT optimized on basket)
- LONG  on UTC weekday in {Fri(4), Sat(5)}
- SHORT on UTC weekday in {Thu(3), Sun(6)}
- FLAT  on {Mon, Tue, Wed}  (Mon/Wed long cells are firm-booked; excluded to avoid dup)
Funding-neutral by construction: 2 long days + 2 short days per week.

IS-only basket day-of-week scan (2023-11-01..2025-06-01, equal-weight 10 alts),
used only to CONFIRM the locked cells, not to pick them:
  Mon +0.42% (t+0.79) | Tue -0.46 (t-1.12) | Wed +0.83 (t+1.78, booked) |
  Thu +0.16 (t+0.35)  | Fri +0.49 (t+1.07) | Sat +0.68 (t+1.75) | Sun -0.56 (t-1.31)
3 of the 4 locked cells (Fri/Sat long, Sun short) are correctly signed and the
strongest non-booked cells; the Thu short is weak-positive on the basket — I am
NOT substituting Tue (that would be IS-fishing); I transfer the pre-validated
expiry-driven cells unchanged and accept the weaker Thu leg.

## Universe (10 liquid alts, all full ~2.6y history)
ARB, AVAX, BNB, DOGE, LINK, OP, SUI, XRP, TIA, SEI (-PERP), Hyperliquid execution.

## Pre-registered variant count: 3 (HARD CAP)
1. gross_frac=0.60  (primary — dd-rail sizing knob, does not change the signal)
2. gross_frac=0.40  (lower-risk sizing)
3. gross_frac=0.80  (higher-risk sizing)
Only the sizing knob varies; the calendar rule and universe are fixed. These are
NOT independent hypotheses (a leverage scalar), so multiple-testing exposure is
effectively 1 calendar rule transferred from a 7/7-validated prior.

## Pre-registered OOS window (frozen)
Bridge date-split at its default ~2025-06-01. Full window 2023-11-01..2026-03-15.
sample_period.end = 2026-03-15 (>90d before today 2026-06-18). NO sliding.

## Submit / no-submit decision rule (frozen)
Submit ONLY if bridge full-window net rf-adj OOS Sharpe >= 0.5 AND OOS-half
positive AND trades >= 50 AND 3 fresh-process re-runs bit-identical. Else no-sub.
