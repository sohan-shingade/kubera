# Pre-registration — alice 2026-06-28

## Claim
On LINK-PERP, a daily Donchian channel breakout with VOLATILITY-SCALED sizing
captures persistent directional moves (continuation), and the vol-scaling — not
the raw breakout — is what survives the IS/OOS regime boundary that flips naive
alt breakouts: it de-risks into chop (high realized vol after a failed breakout)
and presses size only when the move is clean (vol contained).

## Mechanism / friction
Trend-following on perps works because levered, funding-paying directional flow
(retail + CTAs) chases moves while the de-grossing cohort (basis desks, MMs) is
slow to fade a clean trend. Vol-scaling targets a constant risk budget, so the
book sizes UP in low-realized-vol breakouts (information-rich, clean follow-
through) and DOWN in high-vol whipsaws (liquidation-driven noise) — this is the
documented reason ETH vol-scaled breakout (ethvsbrk30) survived OOS where raw
alt breakouts (AVAX/ARB/SEI/RENDER) regime-flipped.

## Why it persists
Capacity/structural: trend-chasing is a persistent behavioral flow in levered
crypto perps; the fade cohort is risk-limited. Vol-scaling is a risk-management
overlay, not an arbed-away anomaly.

## Pre-registered variants (HARD CAP = 6, related_signals_tried = 6)
Daily resolution. Entry = Donchian N-day high/low breakout. Exit = opposite
N/2-day channel (classic turtle), so book is deployed ~continuously and two-sided.
Vol-scaled sizing: notional = equity * vol_target / realized_vol_Nd, capped at
cap*equity.
  - N in {20, 40}
  - vol_target in {0.02, 0.03}  (daily)
  - cap fixed = 1.5, exit channel = N/2 fixed
  => 2 x 2 = 4 entry/voltarget combos, + 2 robustness (N=30 @ both vt) = 6.

## Pre-registered OOS window (FROZEN before seeing results)
Full LINK hourly span aggregated to daily: 2023-11-01 -> 2026-06-19.
IS  = 2023-11-01 -> 2025-08-31  (~first 67%)
OOS = 2025-09-01 -> 2026-03-20  (last ~30%, ends >=90d before today 2026-06-28)
Decision rule: SUBMIT iff a pre-registered variant has IS Sharpe > 0 AND OOS
Sharpe > 0.5 net-of-fees AND OOS trades >= 50 AND dd within 20% rail. Else NO-SUB.
