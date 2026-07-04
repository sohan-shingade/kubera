# Pre-registration — BTC failed-breakout (false-break) reversal

**Researcher:** researcher_so  **Date:** 2026-06-17  **Market:** BTC-PERP (Hyperliquid exec)

## Claim
On BTC, a Donchian breakout that is *rejected intrabar* — price pokes above the
trailing N-hour high (or below the N-hour low) but the bar CLOSES back inside the
channel — is followed by mean reversion over the next H hours. Plain channel-fade
is dead on BTC (breakouts that hold tend to continue); this strategy fades ONLY
the failed subset, not all channel touches.

## Mechanism (frictions + participants)
Breakout/stop-entry algos (CTAs, retail breakout bots) cluster resting stop and
breakout-entry orders just beyond the visible N-hour range. A poke past the level
triggers that cluster, but when the move cannot find continuation buyers/sellers
the bar closes back inside the range — a liquidity grab / stop-hunt. The freshly
filled breakout cohort is now offside and must unwind, supplying flow that pushes
price back toward the channel interior. The selection (close back INSIDE after an
intrabar poke) is what distinguishes a trapped-cohort reversal from a genuine
breakout that holds and continues.

## Why it persists (behavioral)
Stop placement just beyond round-number / visible-range extremes is a sticky,
documented retail+algo behavior; the cohort that gets trapped is structurally
forced (margin / stop-out), not discretionary, so the unwind flow is price-
insensitive and not easily arbed away within the funding cycle.

## Pre-registered variants — EXACTLY 6 (frozen before data contact)
Channel lookback N ∈ {72, 168} h ; hold H ∈ {24, 48} h ; both-sided fade.
  v1: N72  H24  both
  v2: N72  H48  both
  v3: N168 H24  both
  v4: N168 H48  both
  v5: N72  H24  long-only (fade failed-LOW breakdowns only)
  v6: N168 H24  long-only (fade failed-LOW breakdowns only)
No other parameters will be swept. Bonferroni n=6 → per-variant t≈2.6.

## Windows (frozen)
- IS screen: 2023-11-01 → 2024-11-01 (first ~year only) to pick the variant.
- Headline full-window bridge run: 2023-11-01 → 2025-10-26 (BTC hourly venue-dup-clean cutoff).
- TRUE post-IS holdout (run once, after variant frozen): 2024-11-01 → 2025-10-26.
- All ≥90d before today (2026-06-17). end=2025-10-26 OK.

## Submit gate (honest)
Submit only if chosen variant: trades ≥ 50 OR turnover ≥ 20x; OOS net rf-adj ≥ 0.5;
IS and true-OOS same sign, no decay > ~0.4. Else no-sub. Reproducibility: 3 fresh
bridge processes within 0.3 Sharpe before submit.

## Data
BTC-PERP Pyth hourly candles only (close + intrabar high/low). No funding, no volume.
Hourly end capped 2025-10-26 to avoid the known multi-venue candle-dup artifact.
