# Pre-registration #2 — funding term-structure z-reversal (alt perp)  2026-07-01

Idea #1 (carry-gated trend) ABANDONED: AVAX net 0.042, IS-half < 0, gate-off ablation
beat gate-on -> gate not load-bearing on AVAX/LINK, does not transfer from TIA.
This is a DISTINCT form (reversion, not trend). Frozen BEFORE touching data for it.

## Claim
On a liquid alt-PERP, when the trailing z-score of the funding term-structure SLOPE
(short-window mean funding minus long-window mean funding) exceeds +/-1.5, fade it:
SHORT when the slope-z is high (24h funding has spiked above its 336h base -> crowded
longs just built, about to pay), LONG when slope-z is deeply negative. Earns positive
net-of-fees OOS.

## Mechanism (friction + participants)
Hyperliquid funding settles hourly. Basis-arb desks (Wintermute, Cumberland, GSR,
Galaxy) hold delta-neutral alt-PERP inventory and earn funding. When 24h-mean funding
spikes well above its 336h base, it signals a fast build of crowded leveraged longs
that have NOT yet been faded by the (capacity-constrained, thin on mid-cap alts)
basis-arb cohort. That crowding mean-reverts as (a) the funding cost bleeds the late
longs and (b) arb desks resize delta-neutral inventory over the next funding cycles,
compressing the slope back toward its base. We fade the slope extreme. Scale-free
z-score (not a raw threshold) so it transfers across alts with different funding
magnitudes.

## Why persists
Capacity/warehousing: the mid-cap alt basis-arb cohort is thin and inventory-bound;
it cannot instantly absorb a crowded-funding build without warehousing single-name
tail risk, so the slope extreme is left to revert on its funding-cycle clock rather
than being arbed away instantly. Informational: the funding slope is a second-order
term-structure signal, not the raw funding level most retail dashboards show.

## Pre-registered variants (CAP = 3, will NOT exceed)
1. AVAX-PERP, short=24h, long=336h, z_window=336h, z_in=1.5, z_out=0.5, max_hold=24h
2. LINK-PERP, same params
3. one param sanity check (z_in in {1.5, 2.0}) on whichever wins — NOT a hill-climb.

related_signals_tried honest = 3. Prior-art siblings: sig_solfundslp01 (SOL),
sig_arbfundts630 (ARB) — same funding-term-structure-reversal FORM, different market.
Bonferroni n=3 -> per-test t ~ 2.39.

## Pre-registered OOS window (FROZEN)
- Full: 2023-11-01 -> 2026-04-01 ; IS-half -> 2025-01-15 ; OOS-half 2025-01-15 ->.
Decision: SUBMIT only if full net oos_sharpe >= 0.5 AND both halves > 0 AND trades
>= 50 AND turnover in [20,500]x. Else abandon and report no submittable edge.
