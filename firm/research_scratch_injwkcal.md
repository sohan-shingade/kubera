# Pre-registration — INJ weekly calendar (2026-06-20, researcher_so)

**Claim:** INJ-PERP carries the same recurring intra-week weekend drift documented
across the liquid alt panel — long Fri+Sat, short Thu+Sun, flat Mon–Wed earns a
positive net-of-fee rf-adjusted Sharpe, both IS and OOS halves.

**Mechanism:** weekly options-expiry + weekend-liquidity cycle. Weekly options
(Deribit/CEX) expire Fri 08:00 UTC; into Thu expiry dealers run short gamma and
de-risk, pressuring spot; post-expiry pre-weekend short-covering bids price up
Fri+Sat; weekend orderbook thinness + Monday-gap-down anticipation drags Sun.
Flow recurs on the clock (operational friction), capacity-limited (a marginal arb
can't warehouse weekend risk at size).

**Why persists:** capacity-limited + operational. Desk hedging/settlement runs on
the calendar, so the flow recurs rather than being arbed into the prior session.

**Why INJ (a-priori, not a market scan):** prior firm research already flagged INJ
as the strongest UNBOOKED weekly-calendar alt (bridge net ~0.53–0.56). Booked
instances: DOGE/XRP/TIA/ARB. INJ has full 2.6y hourly data. This is a
confirmatory test of an ESTABLISHED pre-registered structure on a new execution
market, NOT a fresh structure search.

**Pre-registered variants (cap 10):** the calendar structure is FIXED (copied from
booked instances, no tuning). I test only `gross_frac` sizing for the 20% dd rail:
{0.20, 0.25, 0.30} = 3 variants. related_signals_tried = 3.

**Pre-registered OOS window (frozen):** full backtest 2023-11-01 → 2026-03-21
(end = today−90d). Internal honesty split: IS = 2023-11-01 → 2025-01-15,
OOS = 2025-01-16 → 2026-03-21. Both halves must be net-positive or I don't submit.

**Rotation check:** theme=calendar (not in last 3: BAB/asym-short/CLV).
market=INJ (not in last 3: alt-basket/DOGE/ETH). No mechanism dup in paper book.

**Submit gate:** full-window oos_sharpe ≥ 0.5 net, trades ≥ 50, both halves +,
turnover 20–500x, dd within rail. Else no submit.
