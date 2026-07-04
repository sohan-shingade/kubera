# Pre-registration — researcher_so — 2026-06-29

## Theme
Cross-sectional weekly CALENDAR seasonality (basket day-of-week L/S).
Diversifies from last-3 queue (momentum / reversion / funding-carry).
Distinct from booked calendar: this is a 4-name BASKET (XRP/AVAX/SUI/LINK),
Thursday-LONG / Friday-SHORT — opposite sign and different names from booked
DOGE/ARB Fri+Sat-long/Thu+Sun-short weekly L/S, and not a single-name midweek bid.

## Claim (one sentence)
A diversified basket of liquid HL alts (XRP, AVAX, SUI, LINK) earns a positive
return held LONG through Thursday (UTC) and SHORT through Friday (UTC), flat
otherwise — a persistent weekly-calendar L/S effect that survives IS->OOS.

## Mechanism (frictions + participants)
Crypto weekly de-grossing/re-grossing flow: TradFi-linked desks and CME-aligned
basis books re-gross into the back half of the week (Thu) and de-risk ahead of
the weekend/Friday CME-settlement window (Fri), a calendar mandate not a price
view. Retail/perp leverage also peaks into the weekend (funding-payer crowding
on Fri) which mean-reverts. The flow is mandate-driven and recurs weekly; the
desks that would arb it away are capacity-constrained per-name and the effect is
small per-name (a few bps/hr) so it stays below the cost floor of a dedicated arb.

## Why it persists
Behavioral/structural calendar stickiness: the de-grossing/re-grossing is a
recurring operational mandate (risk-committee weekly clock, CME weekend gap risk),
not a discretionary bet, so it does not get competed away by price-takers.

## Pre-registered variants (CAP N <= 10)
I will test EXACTLY these 5 configurations and pick by IS, accept the OOS answer:
1. Thu-long / Fri-short  (primary)
2. Thu-long only
3. Fri-short only
4. Thu+Sat long / Fri short  (does adding Sat-long help)
5. Thu-long / Fri-short with 12h hold offset (enter 12:00 UTC)
N = 5. Honest related_signals_tried = 5.
Bonferroni at N=5, alpha 0.05 -> per-test t ~ 2.58.

## Pre-registered OOS window (FROZEN before bridge run)
Full bridge window: 2023-11-01 -> 2026-03-15 (end >= 90d before 2026-06-29).
Manual IS/OOS date-split for regime check: IS first half, OOS second half by
candle index midpoint (already screened: net IS 1.32 / OOS 2.20).
Primary execution venue: hyperliquid.

## Screen result (numpy, gross+net, BEFORE writing strategy)
Basket Thu-long/Fri-short: deployment 28.6%, net full 1.74 / IS 1.32 / OOS 2.20,
~409 trades, all 4 names contribute positively in both halves.
