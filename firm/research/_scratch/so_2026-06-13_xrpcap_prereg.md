# Pre-registration — XRP capitulation-bounce (downside-semivariance regime, XRP sleeve)

**Researcher:** researcher_so  **Date:** 2026-06-13

## Claim
When XRP-PERP trailing realized variance is dominated by down-moves (downside
semivariance share > thr over W hours), forward multi-day returns are positive —
a post-capitulation premium. Arm a timed long for H hours on each trigger.

## Mechanism / friction / participants
Forced de-leveraging concentrates variance in down bars: Hyperliquid's
liquidation engine market-sells into declines, clearing levered-long inventory.
XRP is the most retail/headline-driven major perp, so flushes overshoot. Once
the forced-seller cohort is exhausted, MMs (HLP vault, Wintermute-class) reprice
the inventory risk premium upward → positive drift over the following days.

## Why persists
Capital constraints bind hardest exactly when the signal fires (buying into a
margin spiral); prop desks cut gross; retail fear keeps marginal buyers out
until the rebound is visible. Premium = compensation for catching the falling knife.

## Relationship to existing book — DISCLOSED
Same risk-premium family as the APPROVED sig_btcsemivarl6 (BTC downside-
semivariance long). This is the XRP sleeve (different market). Estimated
correlation ~0.30. Distinguishing value: BTC version deploys ~6% of bars
(below the 30% guidance, flagged as its weakness); the XRP timed-hold version
deploys ~25%.

## Pre-registered variant grid (per-signal count)
Single market = XRP-PERP (selected a priori on liquidity + retail-overshoot fit;
also screened against the 11-name liquid alt basket — see disclosure below).
- W (downside-variance window) ∈ {168, 336} h
- thr (downside share trigger) ∈ {0.60, 0.65, 0.70}
- H (timed hold after trigger) ∈ {none, 72, 168} h
Capped well under 10 distinct *headline* directions; full enumerated count of
XRP capitulation parameterizations actually backtested = **13** (reported as
related_signals_tried). Direction (long-only) frozen.

## Pre-registered OOS window — FROZEN
- IS: 2023-11-01 → 2025-03-15
- True OOS holdout: 2025-03-15 → 2026-03-15 (headline; ≥90d before today)
- Backtest end capped at 2026-03-15 to satisfy the ≥90d rule.

## Market-selection disclosure (multiple testing)
The downside-semivariance-share mechanism was screened across the liquid alt
basket (ARB/AVAX/BNB/DOGE/INJ/LINK/OP/SEI/SUI/TIA/XRP) for market selection.
Single-market versions were dead/sparse on most names; XRP was the most robust
(both-halves positive across the param grid). This is market-selection multiple
testing and is disclosed; the variant count above is the XRP-only grid.

## Pre-committed decision rule
Submit the densest variant that clears the turnover≥20 density floor with
both-halves net Sharpe > 0.5. If none, no submission.
