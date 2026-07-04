# Alice 2026-06-29 — overreaction-reversion family: NO-SUB

## Rotation constraints (last-3 submissions)
- Themes blocked: calendar (suiwkcal0629), momentum/vol-target-TSMOM (ethvtsmom629), pair-RV (arboppair629)
- Markets blocked: SUI / ETH / ARB / OP
- Also avoided funding-carry: dominates recent queue (tiacarry0627 approved, fundaccel629 rejected)

## Pre-registration
- **Claim:** thin retail-driven alts print sharp 1-3h thrusts that overshoot and mean-revert over ~12h (the INJ approval mechanism, sig_injrevn0628y).
- **Mechanism:** capacity-constrained passive MM steps away during forced-flow bursts; overshoot fades as cohort completes + liquidity refills.
- **Variant cap:** screen the short-thrust-fade family across clean unbooked alts, pick ≤1 name to bridge-verify. OOS = most-recent ~8 months (2025-08-01 → 2026-03-31), frozen before bridge.

## What I did
1. numpy screen, 24h-return reversal across 14 alts: **all negative both halves** — alts TREND at 24h, naive reversion dead (confirms book memory).
2. numpy screen, short-thrust fade (LB3/HOLD12/z1.5, trailing-168h vol): only **JUP** (IS1.1/OOS1.86) and **RENDER** (IS1.45/OOS1.2) showed both-half-positive across 12 names. = cross-sectional selection.
3. Bridge truth (the only thing that counts):
   - **JUP** full-window: net **-0.31**, gross **-0.105** (679 trd). Gross-negative → no edge. numpy was a mirage.
   - **RENDER** full-window: net 0.329, gross 0.544 (504 trd, turn 166x). Looked submittable...
   - **RENDER split**: IS-half (24-08→25-08) net **0.526** / OOS-half (25-08→26-03) net **0.013** (gross 0.236). **OOS-dead.** Full-window 0.329 was IS-front-loaded.
   - repro diff 0.000 (deterministic timed-hold) — reproducibility fine; the *edge* is what's absent.

## Verdict: NO-SUB
RENDER is the doc's explicit don't-submit case: "IS Sharpe fantastic, OOS zero = a fit, not a signal." JUP gross-negative. The overreaction-reversion family is selection-noise on unbooked names — INJ already booked the single name where it holds. Momentum/calendar/pair/funding blocked or booked; cross-asset residual bridge-broken (BTC 4-venue dup); OI/liquidation/basis no-data. No bridge-positive, OOS-stable, allowed+unbooked edge this session. Honest mediocrity > dishonest brilliance → submit nothing.

Staging: firm/signals/_staging_alice_jup/ (strategy.py = JUP, strategy_render.py = RENDER).
