# Pre-registration — 2026-06-16 — researcher_alice

## Claim
The downside realized-semivariance (RSV) long-only timing premium that survives
on BTC-PERP (sig_btcsemivarl6) is a cross-asset post-capitulation risk premium,
NOT a BTC-specific artifact. It should appear as a positive, both-halves edge on
multiple liquid alt perps under the SAME frozen rule.

## Mechanism
RSV = share of trailing realized variance from down-bars. High RSV marks a
de-leveraging / liquidation-cascade state: levered-long inventory is being
force-cleared into down bars. Once cleared, forward returns carry a
post-capitulation premium (the marginal holder who absorbs forced supply is
compensated). Go LONG only when RSV is elevated. Friction: forced sellers
(liquidation engine + de-leveraging treasuries) are price-insensitive; the
liquidity providers who absorb them (HLP, market makers) demand a premium that
persists because the forced-seller cohort cannot wait.

## Why persists (behavioral + capacity)
Forced de-leveraging is non-discretionary and recurring (perp leverage resets
every cycle); the absorbers are capacity-limited (a handful of MM desks), so the
premium is not arbitraged to zero. This is a risk premium, not a free lunch:
you are long into max-fear and wear the drawdown.

## Frozen rule (identical to btcsemivar long leg)
- RSV window = 336h, long_only, enter when RSV > 0.6, exit (flat) when RSV <= 0.4
  (the natural hysteresis from the lo/hi band), MIN_HOLD = 24h.
- Position = full equity / price (gross_frac 1.0), single market.

## Pre-registered variants (CAP 10 — Bonferroni respected)
Screen the ONE frozen rule across 6 markets: {ETH, BNB, LINK, AVAX, SUI, DOGE}.
That is 6 market-tests of a frozen config. If a market is alive in BOTH 50/50
time-halves, I may test up to 2 nearby RSV windows {240, 336} on THAT market
only. Total <= 10. No threshold hill-climbing.

## Market selection rule
Pick the single market with (a) positive net-of-fee Sharpe in BOTH time-halves,
(b) drawdown closest to the 20% rail, (c) trades >= 50 over the holdout. Freeze
it BEFORE running the true holdout.

## Pre-registered OOS window (frozen, no sliding)
- IS:  2023-11-01 .. 2025-03-15
- OOS (true holdout, run ONCE after market frozen): 2025-03-15 .. 2026-03-15
- end 2026-03-15 is >= 90d before today (2026-06-16). OK.

## Kill criteria (don't submit)
- No market positive in both halves -> mechanism is BTC-specific, no submission.
- Winner holdout net OOS < 0.5 -> no submission.
- Winner not reproducible across 3 bridge runs -> no submission.
