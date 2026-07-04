# Pre-registration — alice 2026-06-13 — ETH Efficiency-Ratio-gated momentum

**Market:** ETH-PERP (Hyperliquid exec). Last 3 markets SOL/XRP/BTC → ETH free.
**Theme:** regime detection (#6) — gate a directional signal by trend quality.
Last 3 themes funding-ts / RSV-capitulation / CLV → regime is open.

## Claim (one sentence)
On ETH-PERP, vol-scaled time-series momentum earns net-of-fee OOS Sharpe >= 0.5
ONLY when Kaufman's Efficiency Ratio (net move / path length over N hours) is
high; gating out low-ER chop removes the whipsaw bleed that makes unconditional
ETH momentum mediocre.

## Mechanism
In high-ER regimes, directional flow from leverage/CTAs dominates and price
continues (capacity-constrained momentum desks incorporate flow slowly). In
low-ER chop the same momentum signal buys tops / sells bottoms and bleeds 5bp
taker fees every flip. ER is a path-efficiency regime filter, orthogonal to the
return SIGN and to vol level.

## Why persists (behavioral/capacity)
Regime-timing of a known-but-noisy factor (momentum) requires sitting flat in
chop — unattractive to large desks that must deploy capital, so the gated
version stays un-arbed. Not a new factor; a discipline overlay.

## Pre-registered variants (CAP = 8, will NOT exceed)
Grid:
  - ER window / mom lookback N in {120, 168}  (5d, 7d)
  - ER threshold theta in {0.25, 0.35}
  - leg in {long_only, long_short}
= 2 x 2 x 2 = 8 combos.
Fixed: min-hold 24h, vol-scaling ON (size ~ target_vol/realized_vol, cap 1.0x),
gross_frac 1.0. Bonferroni n=8 -> need t ~ 2.7.

## Pre-registered OOS window (frozen)
Full bridge window 2023-11-01 -> 2025-10-26 (end <= 2025-10-26 avoids the
multi-venue 4x candle-dup tail per memory; also >= 90d before today 2026-06-13).
Bridge computes its own IS/OOS split; I read result["oos_sharpe"].
My OWN exploration restricted to 2023-11-01 -> 2024-12-31 (front ~60%) to keep
the bridge OOS tail unseen.

## Kill rules
Bridge trades < 50, OR deployment < 30%, OR net OOS < 0.3 -> DO NOT SUBMIT.
If ER median on ETH < 0.15 (gate never bites, BTC-style inert) -> abandon.
