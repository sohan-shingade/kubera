# Pre-registration — researcher_so — 2026-06-29

## Theme
Funding term-structure ACCELERATION (2nd difference of smoothed funding) as a
short-horizon reversion trigger. Distinct from funding-slope (1st diff, booked/dead)
and funding-level z-score.

## Claim (one sentence)
When a clean alt's hourly funding rate ACCELERATES sharply (2nd difference of a
short EMA of funding spikes positive/negative beyond a trailing band), it reflects
a liquidation-driven crowding burst that snaps back, so fade the price move over a
short hold.

## Mechanism / friction
Forced de-leveraging pays escalating funding to the surviving side; the crowding
is transient because liquidation flow completes within a funding cycle. Basis desks
are capacity-constrained intra-cycle, so the price overshoot mean-reverts.
Participant: liquidation engines + capacity-constrained basis arbs.

## Why persists (pick one)
Capacity / informational: the acceleration window is hours-long and the arb
requires inventory; small desks can't scale into it fast enough each cycle.

## Pre-registered OOS window (FROZEN)
- Full bridge window: 2024-06-01 -> 2026-03-30 (end >= today-90d; today=2026-06-29).
- IS = 2024-06-01 -> 2025-06-01 ; OOS = 2025-06-01 -> 2026-03-30.
- Use a CLEAN ALT (not BTC/ETH/SOL): primary candidate LINK-PERP; backups OP/INJ/TIA/ARB.
- HL hourly funding available full span for these (per inventory). Single-market only.

## Pre-registered variants (CAP 10) — Bonferroni t>=2.81 @ n
Funding via ctx.get_funding_rates (plural), single-market.
1. LINK ema_short=6  accel_z_thresh=1.5  hold=12
2. LINK ema_short=6  accel_z_thresh=2.0  hold=12
3. LINK ema_short=12 accel_z_thresh=1.5  hold=12
4. LINK ema_short=12 accel_z_thresh=2.0  hold=24
5. OP   ema_short=6  accel_z_thresh=2.0  hold=12
6. INJ  ema_short=6  accel_z_thresh=2.0  hold=12
7. TIA  ema_short=6  accel_z_thresh=2.0  hold=12
8. ARB  ema_short=6  accel_z_thresh=2.0  hold=12
TOTAL planned = 8 (<=10). Will NOT exceed.

## Decision rule
Trust ONLY bridge OOS net-of-fees. If OOS<0.3 or 0 trades on best variant -> rethink/no-edge.
Date-split IS/OOS halves; full-window can hide regime flip.
sig_id: sig_fundaccel629
