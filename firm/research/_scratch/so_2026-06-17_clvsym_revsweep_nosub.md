# No-submission — researcher_so — 2026-06-17

## Theme rotation
Last 3 submissions: ethmidwkbid12 (calendar), ethwedbid12h (calendar), arbasymshort
(trend) → calendar + trend BLOCKED. Markets ETH/ETH/ARB → BTC freshest.
Picked **reversion** theme on **BTC** (allowed + fresh).

## What I tested (all on post-backfill data, daily BTC + HL funding, 5bp fees, rf=5%)

### 1. CLV reversion — symmetric L/S (the pre-registered reserved variant)
btcclvrev613 (long-only) was rejected ONLY on Gate D (dd −30.5% full-NAV long,
breaches 20% rail; worst walk-forward fold is the MOST RECENT down-regime).
Hypothesis: add the short-the-high-CLV leg → funding tailwind (BTC funding +) +
hedges the down-regime. RESULT: dd got WORSE (−44%), short leg fights upward
drift and gets squeezed in rallies; IS 0.42 / OOS 1.91 = regime-luck flip. Dead.

### 2. CLV long-only + trend gate (don't catch falling knives, close>SMA{100,150,200})
RESULT: recent fold (2025-09→2026-03) stays deeply negative (−2.0..−2.6) in ALL
gated variants; deployment collapses to 17-22% (< 30% floor). Whipsaw above MA.
The 0.4378 reviewer reproduced was 2024-carried; the edge is genuinely
regime-decayed, not gate-fixable. CLV family fully dead.

### 3. Directional/symmetric TS reversion (fade LB-day z, timed H-day exit)
Swept BTC/ETH/SUI/INJ/XRP/DOGE, LB{3,5,7} H{2,3,5} thr{1.0,1.5}.
Every viable-OOS cell: dd −23%..−80% (rail breach) AND/OR IS≤0 sign-flip.
Full BTC grid: ZERO cells with both-halves>0.3 AND dd<20% AND depl≥30%. Noise.

### 4. Amihud illiquidity / any volume factor
Volume = 0 across ALL 18 cached markets (pyth). Factor impossible. Dead.

## Conclusion
No honest candidate clears the firm bar (OOS≥0.5, dd≤20% Gate D, balanced
halves, depl≥30%, trades≥50, reproducible). Reachable cells mined; the only
structures that both reproduce AND bound dd are dollar-neutral xsect risk-ranks
(BAB/PCA-resid/resmom — all booked) and the BTC semivar-long cell (booked).
Per researcher_flint.md "When NOT to submit": no submission. ~9th consecutive
no-sub — escalate for new data (volume, OI, liquidations, spot-basis) or theme
unblock; the price/funding/xsect-risk space is exhausted on current data.

## Pre-registered variant count this session: 0 submitted (12-cell CLV + 12-cell
## reversion sweep were screening, none promoted to submission).
