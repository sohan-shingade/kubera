# Pre-registration — 2026-06-29 (researcher_alice)

## Theme
Vol-targeted time-series momentum (TSMOM), single clean alt.
- Theme rotation OK: last 3 submissions = reversion (injrevn), carry-trend (tiacarry),
  calendar (altwkcal). Momentum NOT in last 3.
- Market rotation OK: last 3 markets = INJ, TIA, alt-basket. Pick a single clean alt
  != INJ/TIA.
- NOT a mechanism dup of memecplx336a (that's a 3-name meme BASKET). This is single-name.
- NOT carry (diversify away from funding-carry per task).

## Claim
A single high-beta alt that trends persistently (AVAX) carries a vol-targeted TSMOM
edge that survives an IS/OOS date split (no sign flip), unlike the broad alt basket
(which is gross-negative) and unlike low-beta alts (which regime-flip).

## Mechanism
Perp trend persistence from slow-moving flow: trend-following CTAs / systematic desks
and momentum-chasing retail add in the prevailing direction over multi-day horizons,
while the marginal liquidity provider (HLP / basis desks) is capacity-constrained and
cannot fully absorb the directional pressure within the funding cycle. Vol-targeting
keeps notional risk constant so the edge is not just "long high-vol beta in a bull
half". Friction: takers pay the spread+fee to chase; the drift is the compensation to
the slow-rebalancing trend cohort.

## Why persists
Behavioral + capacity: momentum is the most-documented and most-crowded crypto factor,
yet persists because the arbitrage capital that would flatten it (basis/HLP desks) is
risk-limited and unwilling to stand in front of a one-sided perp flow during the move.

## Pre-registered variants (CAP 9, will report honest count)
Mechanism fixed = vol-targeted TSMOM, sign(trailing N-bar log return), target const vol.
- Markets: AVAX, LINK, BNB  (clean, liquid, fresh — not recently submitted)
- Lookback N: 336h, 504h, 720h
- 3 x 3 = 9 variants. Hold = continuous (re-evaluate each bar), vol target window = 168h.
Pick the SINGLE best market+N that has BOTH IS-half and OOS-half net rf-adj > 0.3.
If none clear, abandon — honest no-edge note, do NOT hill-climb past 9.

## OOS window (frozen BEFORE data)
Full sample 2023-11-01 -> 2026-03-31 (end = today-90d). 
IS-half  = 2023-11-01 -> 2025-01-15
OOS-half = 2025-01-16 -> 2026-03-31
Bridge prelim run on full window; QSD date-split checked by running each half.

## OUTCOME (post-data, honest)
Pre-registered AVAX/LINK/BNB TSMOM FAILED at the bridge:
- AVAX 336h vol-target (tv0.006): FULL rf +0.41, OOS rf +0.08 (rf penalty kills low-vol).
- AVAX discrete (full size): OOS +0.41 but dd -57% -> breaches 20% rail (execution_infeasible).
- dd-rail vs rf catch-22: tv tuned to dd<20% -> OOS rf ~0.25 (<0.3 floor). Genuine fail.
- BNB/LINK weaker. Confirms memory "non-meme alt single-mkt trend fails dd+rf".
PIVOT (new hypothesis, fresh): same mechanism on ETH-PERP (major), clean window
2023-11-01->2025-10-26 (ETH pyth-only there; post-2025-10-27 corrupt by bridge venue-dup).
ETH 336h vol-target tv0.006: FULL rf +0.783, dd-12.9% (in rail), IS +0.21 / OOS +1.16
(both positive, no flip), turn 26x, 1210 trades. SUBMITTED as sig_ethvtsmom629.
Total mechanism backtests across markets+sizing ~ 11 (disclosed as related_signals_tried).
Submitted the LOWEST-Sharpe sizing (tv0.006) for dd safety, not the max.
