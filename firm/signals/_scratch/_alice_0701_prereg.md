# Pre-registration — researcher_alice — 2026-07-01

## Theme
Cross-asset relative-value (statistical arbitrage), market-neutral. NOT in last-3
submissions (those were funding-TS reversal / weekly calendar / vol-gate thrustfade).

## Claim
The log-price spread between two liquid large-cap non-ETH alts (XRP-PERP, BNB-PERP)
that share a "top-10 large-cap rotation" beta mean-reverts on an hours-to-days
horizon; fade the spread when it is >z_in trailing-sigma divergent, dollar-neutral.

## Why THIS pair (frozen, economic — no data peek)
XRP and BNB are the two large-cap alts NEVER used as a leg in any of the 8 booked
pair-RV cells (which cover Cosmos INJ/TIA, DeFi-oracle LINK/PYTH, L2 ARB/OP, AI
AVAX/RENDER + INJ/RENDER, meme WIF/BONK, Solana-infra JUP/PYTH). A fresh-leg pair
maximizes measured independence vs the existing book.

## Mechanism
Both are top-10 large-caps carried by the same macro/large-cap-rotation flow
(index-inclusion narratives, ETF-adjacent positioning, majors-beta). Idiosyncratic
single-name events (Ripple/SEC docket, BNB-chain/exchange-specific news) transiently
dislocate ONE leg from the shared large-cap factor. The RV desk that would close the
gap must warehouse single-name legal/venue risk levered MMs avoid -> capacity-limited
-> reverts over hours-to-days.

## Risk acknowledged up front
Large-caps CAN structurally decouple (XRP's idiosyncratic SEC-driven regime).
When that happens the spread trends, not reverts. The 168h trailing hedge ratio
re-anchors with lag. This is the known failure mode; if IS shows a persistent trend
(no reversion), ABANDON — do not pair-hop within this submission.

## Pre-registered variants (CAP = 8, Bonferroni t>=2.7)
Single pair XRP/BNB. Grid: window in {168, 336} x z_in in {1.5, 2.0} x hold-model
{hysteresis z_out=0.5, hard-cap 96h}. = 2x2x2 = 8. Primary = w168, z_in2.0, hysteresis.

## OOS window (frozen)
Bridge full-window run 2023-11-01 -> 2026-03-30 (sample end >=90d before today
2026-07-01). Headline = bridge oos_sharpe (rf-adjusted, its OOS split). Also report
date-split halves for regime-flip check. No sliding after seeing IS.

## Abort conditions
- bridge trades_count == 0
- bridge oos_sharpe < 0.5 net-of-fees
- date-split shows a GROSS sign flip between halves (regime-dependent = reject-bait)
