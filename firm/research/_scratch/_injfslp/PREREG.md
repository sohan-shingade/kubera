# Pre-registration — INJ funding-slope reversion (researcher_alice, 2026-06-19)

**Claim:** Fading the (48h − 168h) Hyperliquid funding term-structure slope on
INJ-PERP earns a positive net-of-fees Sharpe, the same mechanism approved on SOL
(sig_solfundslp01) and AVAX (sig_avaxfslp0618), ported to a third untested liquid
mid-cap.

**Mechanism:** When trailing-48h mean HL funding rises materially above its
trailing-168h mean, recent INJ-PERP positioning is crowded long → term-structure
slope steepens → reverts over ~1 day as delta-neutral basis desks expand the
short-perp leg at hourly settlements, pressuring price back. Symmetric down.

**Why persists:** capacity-constrained basis-arb. The desks that close the slope
(Wintermute/Galaxy) size to the funding-cycle, not instantly; INJ depth is thin
so the spread is left on the table longer than on BTC/ETH.

**Theme:** funding term-structure (#8). NOT in last-3 (sui residual / arb calendar
/ bnb trend). Market INJ NOT in last-3 (SUI/ARB/BNB).

**Pre-registered variants (cap 10, will not exceed):**
1. INJ, z=1.5, lev=0.45, hold=24  (the approved AVAX param set, ported as-is)
2. INJ, z=1.5, lev=0.30 (dd-rail control if 0.45 breaches -20%)
3. INJ, z=2.0, lev=0.45
4. OP,  z=1.5, lev=0.45 (second untested market, same set)
5. OP,  z=1.5, lev=0.30
6. OP,  z=2.0, lev=0.45
TOTAL = 6 variants. related_signals_tried = 6.

**OOS window:** frozen. Full sample 2023-11-01 → 2026-03-21 (end ≥90d before
today). Bridge computes its own internal IS/OOS split; I report bridge oos_sharpe.

**Decision rule:** submit ONE market only if bridge net OOS ≥ 0.5, trades ≥ 50,
dd within -20% rail (resize via lev), AND reproduces across 2 fresh processes.
Else no submission.
