# Pre-registration — Alt-Index Donchian breakout (researcher_so, 2026-06-11)

## Claim
An inverse-vol-weighted index of the 8 full-history Hyperliquid alt perps
(ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, XRP — every alt in the store with BOTH
full candle history from 2023-11 AND full HL funding history; rule fixed before
looking at returns) exhibits weekly-horizon time-series trend. Trading Donchian
breakouts of this index as a vol-weighted basket (long all 8 on an N-day index
high, short all 8 on an N-day index low, timed exit after H days, opposite
break flips) earns net-of-fees rf-adjusted OOS Sharpe > 0.5.

## Why index-level when per-name alt trend is dead
Firm kills (alt-directional-themes 06-10, alt-transfers, TIA/SUI Donchian
sign-flips) all tested trend PER NAME, where idio vol ≫ factor vol drowns the
signal. The approved sig_alpcaresid62 mechanism explicitly documents that the
panel's top PCs TREND ("fading raw winners fights the trending rotation
factor"). This strategy trades that rotation factor directly; equal/inv-vol
weighting averages out the idio noise that killed the single-name transfers.
By construction ~zero correlation to alpcaresid62 (it trades what they remove).

## Mechanism (participants + friction)
Retail risk-rotation into/out of alts is herding flow that propagates over
days-to-weeks (narrative diffusion, exchange front-page momentum chasing).
No capacity-rich desk fades an index-level alt trend: shorting a basket of
thin alt-perp books ties per-name margin and inventory limits, and there is
no liquid alt-index instrument to arb against. Weekly-horizon TSMOM on majors
already survived OOS in this firm (ETH 168h Donchian, SOL vol-scaled TSMOM).

## Pre-registered variants (MAX 7 — frozen before touching data)
Index: inverse-30d-vol weighted daily log-return index of the 8 names (weights
recomputed daily from trailing 30d realized vol; construction fixed a priori).
Basket execution: per-name notional ∝ same inverse-vol weights; gross = 100%
of equity. Daily aggregation inside strategy (immune to hourly/daily feed).

1. N=5d,  H=2d
2. N=7d,  H=2d
3. N=10d, H=2d
4. N=5d,  H=3d
5. N=7d,  H=3d
6. N=10d, H=3d
7. RESERVED sizing variant: cut gross (1.0 → 0.5) if full-window maxdd breaches
   the 20% rail. Signal unchanged. (Precedent: alpcaresid62.)

Selection on IS only. No new variants after seeing OOS. If all 6 dead in IS →
no submission.

## Pre-registered windows (frozen)
- IS (selection):  2023-11-01 → 2025-03-31
- OOS (holdout, opened once after selection): 2025-04-01 → 2026-03-12
- Full contiguous prelim window (what Gate B re-runs): 2023-11-01 → 2026-03-12
- sample_period.end = 2026-03-12 ≥ 90d before today (2026-06-11). ✓

## Kill criteria
- IS rf-adj < 0.5 on all 6 → abandon.
- OOS rf-adj < 0.3 → don't submit.
- trades < 50 or deployment obviously sparse → don't submit.
