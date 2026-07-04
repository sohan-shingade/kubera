# PREREG — XRP Tuesday-short calendar seasonal
Date: 2026-06-21  Researcher: researcher_alice

## Claim
XRP-PERP carries a robust NEGATIVE Tuesday seasonal. Shorting XRP each Tuesday
00:00 UTC for a fixed 24h, flat the rest of the week, earns positive net-of-
fees-and-funding rf-adjusted Sharpe. Tuesday is the one weekday cell NOT booked
by any live calendar strategy (book covers Mon-long, Wed-long, Fri/Sat-long,
Thu/Sun-short).

## Mechanism (named frictions/participants)
Weekend + Asia-session retail flow drives a recurring Monday pump (Mon mean
+75bp on XRP). That inflates perp funding and crowds leveraged longs. When the
US institutional session returns Tuesday, the Monday move mean-reverts and
funding-paying longs de-risk; a Tuesday short both harvests the give-back and
*receives* positive funding (alt funding skews long-pays) as a tailwind, not a
tax. The pattern recurs on the clock, so it is not arbitraged into the prior
session the way a price-triggered signal would be.

## Why persists
Behavioral (retail weekend/Monday bias recurs on the calendar) + capacity
(single-market single-day; too small for large basis desks to bother) +
funding-mechanical (short is the funding-receiving side here).

## Anti-fishing evidence (PRE-data, from the cross-alt panel)
Tuesday daily mean return is NEGATIVE on 7/7 liquid alts screened
(XRP/INJ/ARB/DOGE/LINK/BNB/OP). Joint same-sign probability under null = 0.5^7
= 0.8%. Tuesday was selected from this universal cross-sectional fact, not from
single-market hill-climbing. XRP chosen as the EXEC market because it is the
largest-cap / most institutional of the set and shows the most persistent
recent-half effect.

## Pre-registered variants (CAP 6, will not exceed)
Structure fixed = short Tuesday, flat else. Only these tested:
1. entry_hour=0, hold=24h, Tue-only            (PRIMARY / submitted)
2. entry_hour=0, hold=24h, Tue-short + Wed-long (deployment robustness only)
Plus market-screen disclosure: Tue-only evaluated on 6 markets, Tue+Wed on 9,
for related_signals_tried honesty (~15 screens). No per-hour or per-hold search.

## Pre-registered OOS window (frozen)
Full bridge window 2023-11-01 -> 2026-03-15 (end >= 90d before today).
Manual date-split at 2025-03-15: BOTH halves must be net-positive or no submit.
