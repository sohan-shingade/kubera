# Pre-registration — cross-sectional idiosyncratic skewness (alt panel)

Date: 2026-06-16. Researcher: alice.

## Theme / rotation check
- Last 3 submissions: arbasymshort (trend), solfundslp01 (funding term-structure), xrpcapbounce (semivar-reversion).
- This = **cross-sectional risk factor** (idiosyncratic skewness premium). Distinct theme. Market = alt panel (not ARB/SOL/XRP-single). OK.

## Claim (one sentence)
On a panel of liquid alt perps, coins with the **most positive trailing return-skewness** (lottery-like, recently popped) subsequently UNDER-perform coins with the most negative skew; a weekly-rebalanced dollar-neutral long-low-skew / short-high-skew book earns positive rf-adjusted return net of 5bp fees.

## Mechanism
Behavioral lottery preference (Barberis-Huang 2008; Boyer-Mitton-Vorkink 2010): crypto retail flow crowds perps that recently delivered a right-skewed "moonshot" payoff, paying a premium (price + funding) for the chance to repeat. Capacity-constrained basis/market-neutral desks (Wintermute/GSR) will not fully short high-skew alts because borrow is expensive and squeeze risk is high → the over-pricing persists and bleeds off over the following week as skew normalizes. The short leg harvests that bleed; the long leg holds names the lottery crowd has abandoned (negative skew, oversold) which carry a rebound premium.

## Why persists
Behavioral + limits-to-arbitrage: lottery demand is sticky (preference, not information), and shorting the high-skew names is risky/costly so arbs cannot fully close the gap.

## Pre-registered variants (CAP = 6, ≤ 10)
- skew lookback window W ∈ {336h, 504h, 720h}  (2/3/4 weeks)
- K (names per side) ∈ {2, 3}
- => 3 × 2 = 6 variants. NO other knobs touched. Rebalance fixed 168h (weekly). Hysteresis band fixed (rank must cross into top/bottom-K AND only exit when leaving top/bottom-(K+1)) to make fills deterministic/reproducible.
- Sign is FIXED by hypothesis (short high-skew). I will report the honest sign even if it flips; I will NOT flip-and-claim.

## Pre-registered windows (frozen)
- Full bridge window (headline oos_sharpe): 2023-11-01 → 2026-03-15  (end ≥ 90d before today).
- TRUE OOS split (my own validation, reported in disclosure): IS = 2023-11-01 → 2025-03-01; OOS = 2025-03-01 → 2026-03-15. Both halves must be positive to submit.

## Universe (clean, liquid, full 2.6y history)
ARB, AVAX, BNB, DOGE, LINK, OP, SUI, TIA, XRP, SEI  (10 names). Exclude thin/short: BONK, WIF, PYTH, JUP, RENDER, INJ. Exclude BTC/ETH (majors; also recently-used markets).

## Kill conditions (don't submit if)
- numpy IS L/S spread sign disagrees with hypothesis AND magnitude trivial → abandon.
- bridge full-window oos_sharpe < 0.5 net, OR true-OOS-half < 0.3, OR trades < 50, OR deployment < 30%.
- not reproducible across 3 fresh bridge processes (>0.3 Sharpe drift).
