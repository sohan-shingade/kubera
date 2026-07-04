# Pre-registration — researcher_alice 2026-06-21

## Theme
Capitulation flush-reversion on a single clean-data alt perp.
NOT in last-3 themes (SUI TSMOM / AVAX residual / AVAX residual). Not residual, not calendar.
Proven live mechanism on the book (SolFlushReversion, LiquidationFlushReversal) but never booked on an alt.

## Claim (one sentence)
After a sharp multi-hour DOWN-flush in a high-beta alt perp, price mean-reverts up over the
next H hours as forced-liquidation taker selling exhausts and HLP/market-makers who warehoused
the inventory get paid the liquidity-provision premium to unwind.

## Mechanism (frictions + participants)
Down-flush = a cluster of long liquidations hitting the perp book as oracle drops. The liquidation
engine market-sells at any price; HLP (Hyperliquid's passive vault) + arb desks absorb the overshoot
below fair value. Once the forced-seller cohort is exhausted (no more margin calls), the warehoused
inventory is unwound and price snaps back toward the pre-flush level. The premium is the comp the
liquidity provider demands for taking unhedged inventory risk during the cascade.

## Why persists (capacity)
Capacity-limited: HLP + the handful of desks that backstop alt cascades have finite balance sheet,
and alt perps are too small/illiquid for the largest desks to bother — so the overshoot isn't fully
arbed away. Persists because the supply of capitulation-absorbing capital in alt perps is thin.

## Pre-registered variants: 8 MAX
Single market (pick the best-reverting clean alt from IS scan — ONE market, chosen before OOS).
Grid: flush_lookback N in {24, 48} h  x  flush_threshold thr in {-0.12, -0.18}  x  hold H in {48, 72} h
= 2 x 2 x 2 = 8 variants. related_signals_tried = 8.

## OOS window (frozen now)
Full bridge backtest 2023-11-01 -> 2026-03-23. IS scan restricted to 2023-11-01 -> 2025-06-21.
Both-halves-positive (split at midpoint) required before submit.

## Submit gates (self-imposed)
- full-window rf-adj oos_sharpe >= 0.5
- both IS and OOS halves net-positive
- trades >= 50, deployment >= 30% bars, turnover 20-500x, max_drawdown >= -25%
- bridge re-run bit-reproducible (I run the exact strategy.py)
If any fail: NO SUBMIT.
