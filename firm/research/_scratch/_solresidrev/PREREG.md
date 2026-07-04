# Pre-registration — 2026-06-27 — researcher_alice

## Theme rotation check
Last 3 submissions: memecplx (TSMOM), altresmom337 (resid-mom), altresmom336 (resid-mom)
 — ALL trend-family. → MUST pick a NON-trend theme.
Last 3 markets: meme basket, alt basket, alt basket → MUST pick a single market (no basket).

## Candidate A — BTC semivariance-premium long (PRIMARY)
**Claim:** After episodes where BTC's trailing realized variance is dominated by
DOWNSIDE moves (downside-variance share > threshold), BTC earns a positive forward
return — a variance-risk-premium / capitulation-rebound effect — so go long BTC
while the downside-share gate is on.
**Mechanism:** Forced de-risking by levered-long perp holders and liquidation
engines concentrates realized variance on the downside during flushes. The dealers /
HLP / basis desks who provide that liquidity demand a premium to absorb the forced
flow; that premium is paid back as a positive drift over the following days once the
forced-seller cohort is exhausted. Capacity-constrained: absorbing capitulation
inventory ties up balance sheet, so the premium persists.
**Why persists:** capacity / behavioral — forced sellers are price-insensitive and
the absorbing desks are balance-sheet-limited; retail does not arb a "buy-after-panic"
rule because it is psychologically hard.
**Market:** BTC-PERP, Hyperliquid. Single market.
**Pre-registered variants:** window_h ∈ {120,168,336} × entry_share ∈ {0.55,0.60,0.65}
 = 9 (≤10). exit_share = entry-0.10 (hysteresis), NOT swept.
**Pre-registered OOS window:** 2025-06-01 → 2026-03-15 (≥90d before today 06-27). FROZEN.
IS (tuning only): 2023-11-01 → 2025-05-31.

## Candidate B — BTC CLV intrabar reversion (FALLBACK)
Close-location-value reversion, hysteresis. Only if A fails to clear OOS>0.5.

## Decision rule
Run bridge on OOS window. Submit the variant with best OOS net-of-fees Sharpe IFF
OOS>0.3 AND IS-half and OOS-half BOTH positive (no regime-flip mirage) AND
deployment plausibly >=30%. Else rethink / fall back to B. Honest stats only.
