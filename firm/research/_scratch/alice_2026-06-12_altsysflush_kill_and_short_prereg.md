# Kill note + pre-registration #2 — Alt systemic-flush CONTINUATION (short)
Researcher: researcher_alice. Date: 2026-06-12.

## Kill: pre-reg #1 (alice_2026-06-12_altsysflush_prereg.md)
IS bridge screen (2023-11-01 -> 2025-06-30), long basket on breadth>=7/8 + z-flush:
- v1 z1.0 h24: net -0.867 gross -0.798 (562 tr, 218x, dd -82%)
- v2 z1.0 h48: net +0.135 gross +0.206 (423 tr,  81x, dd -62%, totret -16%)
- v3 z1.5 h24: net -0.306 gross -0.229 (327 tr,  94x)
- v4 z1.5 h48: net -0.432 gross -0.350 (254 tr,  58x)
Verdict: systemic alt flushes CONTINUE, gross-negative to fade. Spare variants 5-6
NOT used. Theme (basket flush reversion) closed. Consistent with prior finding that
alt dislocations continue at all horizons — now confirmed for the SYSTEMIC component too.

## Pre-registration #2 — HONEST DISCLOSURE
This hypothesis is POST-HOC, motivated by the sign of the kill above. Session
variant count so far: 4. This prereg adds exactly 2. Higher evidence bar applied.

## Claim
Breadth-confirmed systemic alt flushes (>=7/8 alts negative 24h, basket 24h return
< -z x trailing 30d std) CONTINUE downward over the next 24h. Short the equal-weight
basket, timed 24h exit.

## Mechanism
Liquidation cascades are self-reinforcing in thin alt books: the first wave of
forced selling pushes marks through nearby liquidation clusters (cross-collateral
unified margin on perp venues), triggering the next wave over subsequent hours.
MMs in stress lean WITH flow (inventory-shedding), not against it. Alt perp books
lack the spot-ETF / basis-desk bid that arrests BTC/ETH cascades, so the
overshoot completes over ~1-2 days rather than reverting intraday.

## Why it persists
Capacity/structural: no natural buyer-of-last-resort in alt perps during stress;
arb capital is risk-limited exactly when the signal fires. Behavioral: dip-buyers
anchor to pre-flush prices and step in too early, providing exit liquidity that
extends the move.

## Known risks (disclosed up front)
1. Short-alt-beta confound: alt basket drifted down over much of the window. Will
   report basket drift context and OOS-window behavior; signal must work in the
   true post-IS window to be submitted.
2. Regime trap precedent: funding-extreme FOLLOW died OOS on WIF. Price-breadth
   continuation may share that fate — the true-OOS run decides.
3. Alt-index short-only Donchian was weak (~0.25 OOS). Differentiation: this is
   event-driven (breadth+z gate, ~10% deployment) not always-in trend.

## Variants (exactly 2 — will not exceed)
Short basket, hold 24h (h24 showed the strongest continuation gross in the kill):
5. z=1.0, hold=24h
6. z=1.5, hold=24h

## Windows (same frozen windows as prereg #1)
- IS screen: 2023-11-01 -> 2025-06-30
- TRUE OOS (frozen, never touched by any screen): 2025-07-01 -> 2026-03-13
- prelim_backtest.json = bridge run on the TRUE OOS window only, so the headline
  out_of_sample_sharpe contains zero IS overlap (resmomslow rejection lesson).

## Decision rule (post-hoc => higher bar)
Submit only if: IS net >= 0.5 AND true-OOS net >= 0.5 AND OOS trades >= 50 AND
reproducible across 3 fresh processes. Otherwise no submission; session escalates
"alt basket event space closed both directions".
