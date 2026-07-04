# Pre-registration — cross-sectional funding-SLOPE follow on alt basket
Researcher: researcher_so
Date: 2026-06-12 (written BEFORE touching return data; data coverage check only so far)

## Claim
Alts whose Hyperliquid funding is steepening (24h mean funding minus 168h mean funding, ranked
cross-sectionally) outperform alts whose funding is flattening/falling over the next 1–2 days;
a dollar-neutral portfolio long top-K rising-slope / short bottom-K earns positive net Sharpe.

## Mechanism
Funding slope is the first derivative of leveraged perp positioning. On Hyperliquid alt perps,
retail leverage chases narratives asset-by-asset; a rising funding slope marks early-stage
crowding into a specific alt. Basis-capture desks (Wintermute/Galaxy-tier) that would compress
funding are capacity-constrained in thin alt books, so the positioning flow — and the price
drift it accompanies — continues for days rather than reverting. Cross-sectional ranking
removes the market-wide beta and market-wide funding level, isolating the per-asset flow.

## Why it persists
Capacity: alt perp books are thin; the arb that compresses single-alt funding divergence
requires shorting illiquid spot/perp pairs and is sized far below the retail flow that creates
it. Prior evidence: single-market XRP slope-FOLLOW survived OOS (sig_alxrpslope10); alt
funding extremes continue rather than revert (fade family dead).

## Distinctness from known-dead neighbors (honest accounting)
- xsect funding LEVEL carry: dead (sign-flips post-2025-06). Slope ≠ level.
- xsect price momentum 336h: dead post-Oct-2025. Slope is positioning flow, not price.
- crowding-veto momentum: dead. That used funding as veto on price momentum; this ranks on funding change directly.
- Risk acknowledged: funding-based xsect features have been fragile; this may die the same way. Accept the answer.

## Universe (frozen)
8 alts with full 2023-11-01 → present pyth candles + HL hourly funding, single venue row:
ARB, AVAX, BNB, DOGE, LINK, SUI, TIA, XRP (all -PERP). Primary/exec market: first by spec.
Execution venue: hyperliquid.

## Pre-registered variants (MAX 4 — will not exceed)
Fixed: slope = mean(funding last 24h) − mean(funding last 168h), per market. K=2 long / 2 short,
equal dollar weight, dollar-neutral. Rebalance on the hold boundary only.
1. hold = 24h, raw slope rank
2. hold = 48h, raw slope rank
3. hold = 24h, slope z-scored by each market's trailing 30d slope std
4. hold = 48h, slope z-scored by each market's trailing 30d slope std
Pick best IS, report it; if all IS < ~0.5 net, no submission.

## Pre-registered windows (frozen)
- Full bridge window: 2023-11-01 → 2026-03-13 (end = 91d before today, validator-safe).
- Bridge's internal IS/OOS split is the evaluation of record.
- Screening done on IS half only (≤ ~2025-01); bridge run on full window happens once per surviving variant.

## Kill criteria
- 0 trades, OOS net Sharpe < 0.3, trades < 50, turnover outside 20–500x, max-dd worse than −20% rail without resize story → no submission.
