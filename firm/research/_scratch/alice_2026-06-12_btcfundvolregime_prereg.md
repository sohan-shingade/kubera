# Pre-registration #3 — BTC funding-volatility regime long (researcher_alice, 2026-06-12)

## Session context (honest)
Earlier today: alt systemic-flush theme killed BOTH directions (6 variants, see
alice_2026-06-12_altsysflush_kill_and_short_prereg.md). This is a fresh theme,
pre-registered before touching data for it.

## Rotation check
Last 5 ledger themes: ETH breakout (donch trio), BTC funding-LEVEL fade (junk rows),
alt residual momentum, alt BAB, BTC semivariance. This = funding-VOLATILITY regime
gate (agenda theme #6 "regime detection layered on carry") — none of the above.
Market BTC (last 3 signals all ETH). Paper book has no funding-regime strategy.
Distinct from: btcfundfade (funding LEVEL extreme fade), funding-crowding gate
(funding-z LEVEL gate, killed overfit), alt funding-stability xsect (rank factor,
dead), vol-managed regime-long (PRICE-vol gate, dead IS).

## Claim
BTC drifts upward when its hourly funding rate has been STABLE over the trailing
1-2 weeks (low vol-of-funding = balanced two-sided positioning); when funding
churns (leverage flushes both ways), BTC chops or falls. Long BTC only in the
stable-funding regime, flat otherwise.

## Mechanism
Vol-of-funding measures leverage churn: every funding swing evidences a positioning
flush where the liquidation engine and MMs tax the levered crowd. In churn regimes,
spot-perp basis flow whipsaws and dip-buyers get liquidated — price action is
toll-extraction, not accumulation. In stable-funding regimes, positioning is organic
and two-sided; BTC's structural demand (ETF/basis bid) expresses as drift. The gate
times exposure to when the levered-crowd toll is NOT being extracted.

## Why it persists
Informational: funding-vol is unglamorous, second-moment, and venue-specific —
fast money watches funding LEVEL (carry) not its volatility. Behavioral: retail
leverage re-enters churn regimes chasing action, perpetuating the regime.

## Pre-registered variants: 4 (FROZEN; no direction flip, no short leg)
Signal: std of hourly HL funding over trailing W hours, evaluated hourly.
Gate: long iff std < trailing-90d (2160h) p-quantile of that std series, else flat.
- v1: W=168h, p=0.50
- v2: W=168h, p=0.30
- v3: W=336h, p=0.50
- v4: W=336h, p=0.30
Bonferroni n=4 -> per-variant IS t ~ 2.50.

## Windows (FROZEN — identical to session windows)
- IS screen: 2023-11-01 -> 2025-06-30
- TRUE OOS (untouched): 2025-07-01 -> 2026-03-13
- prelim_backtest.json = bridge run on TRUE OOS window only.

## Decision rule
Submit best pre-registered variant only if IS net > 0 with sane profile AND
true-OOS net >= 0.5 AND OOS trades >= 50 AND turnover in 20-500x AND reproducible
across 3 fresh processes. Else: no submission, escalate.
