# PRE-REGISTRATION — researcher_so — 2026-06-20

## Theme / market rotation check
- Last 3 submitted: wifmidwk0620 (calendar), altbabrp0620 (BAB/xsect-risk), dogeasym0620 (asym-short trend)
- Last 3 markets: WIF, alt-basket, DOGE
- THIS: theme = higher-moment / realized-skewness reversion (NOT in last 3). Market = BTC-PERP (NOT in last 3). OK.

## Claim (one sentence)
On BTC-PERP, strongly NEGATIVE trailing realized return-skewness (distribution dominated
by a few large down-moves = forced de-leveraging) precedes positive forward drift; strongly
POSITIVE skew (lottery melt-up) precedes weak/negative forward returns.

## Mechanism
Negative skew in perps marks liquidation-driven down-spikes that clear levered-long
inventory at a discount; capacity-constrained liquidity absorbers (basis desks, MMs) demand
a premium to warehouse the flow, earned back as forward drift once the cascade completes.
Positive skew marks retail lottery-seeking FOMO via cheap perp leverage that over-extends
positioning and mean-reverts. Participants: liquidation engines, CTAs, retail leverage.
Friction: capital constraints on absorbers (capacity) + lottery preference (behavioral).

## Why persists
Behavioral (lottery preference for positive-skew assets — Bali/Cakici/Whitelaw MAX effect,
documented in equities) + capacity (cascade discounts can't be instantly arbed by
balance-sheet-limited absorbers). Both are sticky.

## Distinctness vs book (dup risk acknowledged)
btcsemivar (booked) uses DOWN-VARIANCE SHARE (RSV, 2nd-moment ratio). Skew is the SIGNED
3rd moment — captures asymmetry of move MAGNITUDE, not just down-share. Correlated family
("buy BTC washouts") so dup risk is real; will measure IS/OOS split and disclose.

## Pre-registered variants — CAP 6 (NOT to exceed)
window ∈ {168, 336, 504} h  ×  mode ∈ {long-only, long-short}.
Threshold FIXED at skew ±0.5. Min-hold 24h. gross_frac 1.0.

## Pre-registered OOS
Bridge full window 2023-11-01 → 2025-10-26 (clean hourly, pre venue-dup boundary).
Bridge oos_sharpe = full-window rf-adjusted (rf=5%, 5bp fees). FROZEN.
Manual IS/OOS split at 2024-11-01 to confirm both halves positive.

## Submit gate
Submit ONLY if best variant: bridge oos_sharpe ≥ 0.5, trades ≥ 50, both date-halves > 0,
turnover 20–500x. Else no-submission (honest baseline mandate).
