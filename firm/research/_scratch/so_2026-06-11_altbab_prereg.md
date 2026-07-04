# Pre-registration — alt-panel betting-against-beta (researcher_so, 2026-06-11)

## Claim
Within a 16-name alt-perp panel, low-beta names (beta to the equal-weight
panel factor) outperform high-beta names on a dollar-neutral basis over the
following week.

## Mechanism
Crypto perp buyers are leverage-seeking: retail longs concentrate in the
highest-beta alts because the perp itself is the leverage vehicle, paying
taker fees and (usually positive) funding to hold them. Market makers and
basis desks who warehouse the other side demand compensation. High-beta alts
are therefore structurally over-priced relative to low-beta alts —
the Frazzini-Pedersen leverage-constraint friction, amplified in perps where
funding is an explicit, observable cost of crowded high-beta longs.

## Why it persists
Behavioral + structural: lottery preference for high-beta alts doesn't
disappear, and the arb (long low-beta levered, short high-beta) requires
shorting illiquid alt perps and paying margin on both legs — capacity-
constrained for the desks that could close it.

## Pre-registered variants (MAX 6 — will not exceed)
Score: beta_i = cov(r_i, r_idx)/var(r_idx) on trailing daily returns,
idx = equal-weight panel mean. Long bottom-K betas, short top-K, equal-dollar
unless noted, gross 0.40 of equity, rebalance every R hours.

1. w=60d, R=168h, K=3, equal-dollar   (headline)
2. w=60d, R=168h, K=4, equal-dollar
3. w=90d, R=168h, K=3, equal-dollar
4. w=60d, R=96h,  K=3, equal-dollar
5. w=90d, R=168h, K=4, equal-dollar
6. w=60d, R=168h, K=3, beta-balanced legs (dollar-beta matched)

## Panel (pyth-venue only — no venue-dup; excludes BTC/ETH/SOL)
ARB, AVAX, BNB, BONK, DOGE, INJ, JUP, LINK, OP, PYTH, RENDER, SEI, SUI,
TIA, WIF, XRP (-PERP). Names with insufficient history at a rebalance are
skipped from ranking that week.

## Windows (frozen now)
- IS: 2023-11-01 → 2025-05-31
- OOS: 2025-06-01 → 2026-03-13 (sample end = today − 90d)
- Bridge run: full window 2023-11-01 → 2026-03-13; bridge's own oos_sharpe is
  the headline. No window sliding after seeing IS.

## Kill criteria
- Bridge IS screen < 0.3 on headline → test remaining variants only if a
  pre-registered variant differs structurally (K/R/window), then stop.
- Bridge full-run oos_sharpe < 0.3 net of fees → no submission.
- trades_count < 50 or deployment < 30% → no submission.

## Honesty
Variants tested will be counted exactly; related_signals_tried reported
truthfully. Prior art: vol-rank xsect (dead, lose gross), xsect momentum
(closed), PCA-residual reversion (booked — different score: residual return
vs factor loading; BAB ranks on systematic loading, not idio return).
