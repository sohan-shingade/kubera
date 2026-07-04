# PREREG — alice 2026-06-30 — high-vol-gated 6h reversion, market transfer

## Claim
The high-vol-regime-gated short-horizon (6h) reversion edge approved on SEI-PERP
(sig_seihvrev0629, OOS rf 0.498, both halves +, corr 0.25) transfers to a liquid
alt OUTSIDE the L1/L2 cluster of the existing gated-reversion siblings
(booked: SEI/LINK/SOL/TIA/INJ). Idiosyncratic large-caps (XRP payments, BNB
exchange-token) should carry lower cell-correlation to that cluster while sharing
the same forced-flow-overshoot mechanism.

## Mechanism / friction (identical to seihvrev)
Forced-flow (liquidation/stop) market orders sweep thin books in high-vol episodes
and overshoot; the RV/MM desk that fades carries inventory+funding risk against the
crowd and is capacity-constrained, so overshoot reverts over ~12h. In calm regimes
flow is informed/trend-following -> fading loses. The vol-regime gate selects the
regime where the liquidity-provision premium is paid.

## FROZEN params (NO tuning — pure transfer of seihvrev)
z_lb=6, vol_lb=168, gate_window=720, gate_pct=0.70, z_entry=1.0, hold=12, cap=0.30

## Pre-registered variants = 4 (markets only)
{ XRP-PERP, BNB-PERP, DOGE-PERP, WIF-PERP } x 1 param set.
Pick the single best market that satisfies ALL: full-window OOS rf >= 0.5,
BOTH date-halves rf > 0 (no regime flip), turnover 20-500x. Prefer lower
family-correlation (XRP/BNB over meme DOGE/WIF) on ties.
related_signals_tried = 4.

## OOS window (frozen BEFORE data)
Full: 2023-11-01 -> 2026-03-31 (end = 91d before today, satisfies >=90d rule).
Date-split: IS 2023-11-01 -> 2025-01-15 ; OOS 2025-01-16 -> 2026-03-31.

## Kill rule
If no market clears (OOS<0.5 or a half flips), submit the best-honest single result
with full disclosure; do NOT tune params to rescue.

## RESULT (2026-06-30) — DEAD, NOT SUBMITTED
Screened 8 markets (liquid: XRP/BNB/DOGE/WIF ; thin: OP/ARB/SUI/AVAX).
NONE clears. Liquid names negative full-window (deep books don't overshoot).
Thin names OP/ARB/AVAX show IS+ / OOS-- regime flip (overfit), SUI neg both.
Vol-gated reversion is market-specific to booked SEI/LINK/INJ/TIA — no transfer.
Abandoned per firm "don't submit OOS<0.3" rule. related form exhausted for new mkts.
