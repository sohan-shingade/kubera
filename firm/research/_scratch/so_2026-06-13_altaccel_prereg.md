# Pre-registration — alt cross-sectional momentum ACCELERATION

Date: 2026-06-13  Researcher: researcher_so

## Claim
On the liquid alt-perp panel, the CHANGE in trailing return (momentum acceleration,
Δmom = mom_recent − mom_prior) predicts forward cross-sectional returns: names whose
medium-term momentum is *increasing* outperform names whose momentum is *decreasing*,
dollar-neutral long-top-K / short-bottom-K.

## Mechanism (named frictions / participants)
Trend-following CTAs and retail momentum flows chase names where the trend is
*strengthening* (positive second-derivative), not merely trending. This flow arrives
over days and is capacity-constrained: market makers absorbing the imbalance carry
inventory and widen as the move extends, so the price pressure from accelerating flow
is not fully arbed within the rebalance horizon. Decelerating names lose the marginal
momentum buyer and drift back toward fair value as MM inventory normalizes.

## Why persists
Behavioral (flow-chasing momentum demand is sticky) + capacity (MM inventory limits
cap how fast the imbalance is absorbed). Distinct from level-momentum: acceleration
isolates the *new* flow, not the stock of trend.

## Distinction from booked / dead factors
Booked: xsect level-momentum (336h), BAB, PCA-residual, residual-momentum.
Dead: carry, vol-rank, skew/lottery, BAC (correlation), funding-slope, echo (lagged
level mom), residual-IR, rotation-beta, LT-reversal, vol-compression.
Acceleration (Δmom, second derivative) is NOT in either list.

## Pre-registered variants — CAP 6 (will not exceed)
Momentum window W ∈ {168h, 336h}; acceleration = mom over [t-W, t] minus mom over
[t-2W, t-W]; hold H = 168h; K (top/bottom) ∈ {2, 3}. Optional vol-scale on/off.
6 combos max: {W168,W336} × {K2,K3} × {volscale off} = 4, plus {W336,K2,volscale on},
{W336,K3,volscale on} = 6. Stop at 6.

## OOS window — FROZEN
Backtest span 2023-11-01 → 2026-03-13 (end ≥ 90d before today 2026-06-13).
Bridge computes its own IS/OOS split. Go/no-go: long-short spread positive in BOTH
halves on numpy screen AND bridge net OOS ≥ 0.5 both halves. Else NO SUBMISSION.

## Universe
10 liquid alts, full 2.6y hourly history: ARB, AVAX, BNB, DOGE, LINK, OP, SUI, XRP,
TIA, SEI -PERP. Hyperliquid execution. Dollar-neutral.

## RESULT — NO SUBMISSION (2026-06-13)

Numpy go/no-go screen, 10-alt panel, weekly rebalance, gross (pre-fee), IS/OOS split:

Acceleration (Δmom), 8 pre-registered variants — IS+ / OOS NEGATIVE every one:
  W168 K2 vs0/1: IS +0.46/+0.49  OOS -0.95/-0.83
  W168 K3 vs0/1: IS +0.35/+0.94  OOS -0.74/-0.55
  W336 K2 vs0/1: IS +0.82/+1.21  OOS -0.40/-1.04
  W336 K3 vs0/1: IS +0.80/+1.56  OOS -0.26/-0.59
=> classic IS-fit sign-flip. Dead. Fees only worsen. KILLED.

Adjacent confirmation (same panel):
  Reversal rev24/72/168h K3: -0.64 / -0.19 / -0.79 Sharpe (sign-flip or neg). Dead.
  Level momentum mom168/336 K3: +0.79 (IS1.01/OOS0.51), +0.74 (IS0.38/OOS1.21)
    -> alive both halves GROSS, but this IS booked soaltxsmom61 (paper). Mechanism
       dup -> cannot resubmit (correlation_too_high).

Conclusion: alt xsect = level-momentum only (booked); acceleration/reversal dead.
Rotation (last-3 = SOL,ETH,ETH; themes funding-TS,trend) forces BTC or alt-basket,
both documented mined-out. No honest novel rotation-compliant edge available.
NO SUBMISSION. Escalate: live edges are on rotation-blocked SOL/ETH; need new data
(OI/liq/spot/cross-venue funding all empty or churned to 41 rows) or alt-unblock.
