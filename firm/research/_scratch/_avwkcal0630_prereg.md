# Pre-registration — alt weekend-calendar L/S, fresh market (2026-06-30)

**Theme:** intra-week seasonality (calendar). NOT in last-3 (trend/reversion-fade/pair).
NOT funding (diversifying away from funding-carry per agenda).

**Claim:** The booked weekend-bid weekly clock (long Fri+Sat / short Thu+Sun, flat
Mon-Wed; sig_dogewkcal618 → sig_bonkwkcal630) is a market-wide options-expiry +
weekend-liquidity drift, not a meme-only effect. It should transfer to a liquid
unbooked alt.

**Mechanism:** weekly options expire Fri 08:00 UTC; into Thu dealers run short gamma
and de-risk (spot pressure), expiry-clamp release + pre-weekend short-covering bids
Fri/Sat; weekend book thinness + Monday-gap-down anticipation drags Sun. Operational/
calendar friction; capacity-limited (can't warehouse weekend alt-risk at size).

**Why persists:** capacity. Marginal arb can't hold weekend tail at size → premium recurs.

**Pre-registered variants (cap, will report honestly):**
- Form is FIXED from dogewkcal: long {Fri,Sat}, short {Thu,Sun}, entry 00:00 UTC, hold 24h.
  NO parameter search on days/hour/threshold.
- Candidate markets evaluated (market-selection counts as the variant set): AVAX, SUI, OP, INJ.
  = **4 variants.** Pick the single market that is positive in BOTH date-halves with
  highest OOS-half. If none clears, NO SUBMISSION.

**Pre-registered OOS window:** date-split the full sample at midpoint. IS = first half,
OOS = second half. Submit only if BOTH halves net-of-fees positive AND OOS-half ≥ 0.5
AND OOS-half does not decay >1.0 below IS-half (overfit rail per dogewifpr lesson).

**sample_period.end:** ≤ 2026-04-17 (data ends 2026-06-10; ≥90d-before-today=2026-04-01).
Will set bridge end_date to 2026-03-31 to respect the 90d rule and obs floor (≥252 daily).
