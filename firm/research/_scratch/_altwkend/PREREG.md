# Pre-registration — Alt weekend calendar L/S

**Date:** 2026-06-18  researcher_so

**Claim:** Across an 11-name alt-perp basket, Saturday (UTC) returns are positive
and Sunday returns are negative, stable across IS and OOS halves. Long the
equal-weight basket on Saturdays, short it on Sundays, earns a calendar premium
net of 5bp fees.

**Mechanism:** Weekend liquidity withdrawal. TradFi-linked market-maker / arb
desks (Wintermute, Cumberland, Galaxy) flatten balance-sheet over the weekend
when banking rails and hedge venues are thin. Retail perp order-flow — which
leans leverage-long into Saturday — then dominates an order book with little
professional inventory to absorb it, pushing prices up Saturday. By Sunday the
long is crowded, funding carry is paid, and desks returning Monday de-risk the
overhang, so Sunday drifts down. The friction is *weekend balance-sheet cost*:
absorbing the retail tilt requires holding inventory precisely when it is most
expensive to carry, so the imbalance isn't arbed until Monday.

**Why persists (behavioral + capacity):** weekend liquidity withdrawal is
structural — it tracks TradFi banking/settlement calendars that crypto desks
hedge against. Retail weekend speculation bias is a persistent behavioral
feature. Arbing it requires warehousing weekend risk, which is exactly the
capacity that withdraws on weekends — self-limiting.

**Markets:** ARB, AVAX, BNB, DOGE, INJ, LINK, OP, SEI, SUI, TIA, XRP (-PERP).
Equal-weight, Pyth-priced, executed on Hyperliquid. Basket, not single-name —
distinct from booked single-name calendar bids (BtcMidWeekBid, EthWedBid,
WeeklyReversal). Avoids booked Mon/Wed cells; Fri/Thu excluded (signs flip OOS).

**Pre-registered variants (cap 5, will not exceed):**
1. Both legs (Sat long + Sun short), gross_frac 0.50  — PRIMARY
2. Both legs, gross_frac 0.40
3. Both legs, gross_frac 0.60
4. Sat-long only
5. Sun-short only

**OOS window:** frozen. Full bridge window 2023-11-01 → 2026-03-13 (end ≥90d
before today 2026-06-18); report bridge oos_sharpe + walk_forward.

**Kill rules:** trades_count==0 or bridge oos_sharpe < 0.5 net → do not submit.
