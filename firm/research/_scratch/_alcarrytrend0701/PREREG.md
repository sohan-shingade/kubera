# Pre-registration — carry-gated 2-week trend (alt perp)  2026-07-01

**Frozen BEFORE touching data.**

## Claim
On a liquid alt-PERP, a slow 336h (2-week) log-momentum position, held ONLY on the
side that ALSO collects Hyperliquid funding (go LONG the trend only when trailing
funding < 0 i.e. shorts pay longs; go SHORT the trend only when trailing funding > 0
i.e. longs pay shorts), earns positive net-of-fees Sharpe over OOS. The funding gate
strips out exactly the crowded-momentum trades where you'd chase the trend while
paying the funding tax — the trades that make naive alt TSMOM bleed.

## Mechanism (friction + participants)
Perp funding is the cost of carrying a directional position. Leveraged momentum
chasers on Hyperliquid pile onto the trending side and PAY funding to hold it
(positive funding in an uptrend = crowded longs). Naive alt TSMOM therefore pays
the funding tax on precisely the crowded side, and eats the mean-reverting unwind
when that crowd flips. This strategy takes the trend ONLY when the crowd is on the
OTHER side — when funding pays you to hold the trend direction. You then collect
carry AND ride momentum that is under-owned (less crowded → less prone to a violent
funding-driven unwind). Basis-arb desks (Wintermute/Cumberland/GSR) warehouse the
delta-neutral inventory that sets funding; they do not take the directional trend,
so the trend leg on the carry-favorable side is left to a smaller cohort.

## Why persists
Behavioral + structural: momentum-chasing retail/leveraged flow reliably crowds the
funding-paying side (they want exposure now and accept the carry cost), so the
carry-favorable trend side stays under-owned. Capturing it requires warehousing
directional trend risk when the crowd is offside, which levered MMs won't do — a
capacity/warehousing constraint, not a free lunch.

## Pre-registered variants (CAP = 3, will NOT exceed)
1. AVAX-PERP, mom_h=336, gate_window=168h, funding_thr=0.0
2. LINK-PERP, mom_h=336, gate_window=168h, funding_thr=0.0
3. gate-OFF ablation (plain 336h TSMOM) on whichever of {AVAX,LINK} wins — to prove
   the funding gate is load-bearing, NOT to hill-climb.

related_signals_tried reported honestly = 3. Prior-art sibling: sig_tiacarry0627
(same carry-gated-trend FORM on TIA). Bonferroni at n=3, alpha=0.05 -> per-test
t ~ 2.39.

## Pre-registered OOS window (FROZEN, no sliding)
- Full window: 2023-11-01 -> 2026-04-01 (end >= 90d before today 2026-07-01).
- IS-half:  2023-11-01 -> 2025-01-15
- OOS-half: 2025-01-15 -> 2026-04-01
Decision rule: SUBMIT only if full-window net oos_sharpe >= 0.5 AND both halves > 0
(no sign flip) AND trades >= 50 AND turnover in [20,500]x. Else abandon.
