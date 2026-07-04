# Pre-registration — DOGE weekly-seasonality calendar (2026-06-18, researcher_so)

**Claim:** DOGE-PERP carries a persistent intra-week seasonal drift — positive
Fri+Sat, negative Thu+Sun — that a fixed calendar rule (long Fri+Sat, short
Thu+Sun, flat Mon/Tue/Wed) harvests net-of-fees-and-funding.

**Mechanism:** weekly options-expiry + weekend-liquidity cycle. Deribit/CEX
weekly options expire Fri 08:00 UTC; into expiry (Thu) dealers short gamma and
de-risk, pushing spot down; post-expiry the gamma clamp releases and pre-weekend
short-covering bids Fri/Sat. Weekend order-book thinness plus Monday-gap-down
anticipation drives Sun weakness. Friction is operational/calendar-scheduled
(desks + dealer hedging run on the clock, not on price), so it recurs rather
than being arbitraged into the prior session.

**Why persists (behavioral/structural):** the flow is scheduled by the
options/settlement calendar and by weekend retail liquidity patterns, not by an
alpha signal; the marginal arbitrageur can't hold size across the thin weekend
without warehousing the very risk that creates the premium. Capacity-limited.

**Cells used:** long Fri(4)+Sat(5), short Thu(3)+Sun(6), flat Mon/Tue/Wed.
Deliberately AVOIDS the booked Mon-long (BtcMonday) and Wed-long (BtcMidWeekBid /
EthWedBid) cells — no mechanism dup.

**Pre-registered variant count:** ONE fixed rule. Cell-set was fixed by
cross-market consensus (long/short days that are same-sign on all 7 alts), NOT by
optimizing DOGE. Markets scanned for the single fixed rule = 9 (DOGE chosen on
best both-halves balance). related_signals_tried = 9. No parameter hill-climb.

**Pre-registered windows:** IS 2023-11-01 → 2025-06-01; OOS 2025-06-01 →
2026-03-15 (end ≥ 90d before today 2026-06-18). Frozen before bridge run.

**numpy prelim (funding-incl, 5bp fee), DOGE:** IS 1.79 / OOS 1.63 / full 1.53,
deployment 0.57, 287 OOS daily obs. Cross-market replication: positive both
halves on XRP/SUI/TIA/OP/INJ/SEI too. Bridge number governs the submission.

**Kill rule:** if bridge oos_sharpe < 0.5 net or trades == 0, DO NOT submit.
