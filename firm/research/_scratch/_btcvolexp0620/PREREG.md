# Pre-registration — BTC vol-expansion continuation

## Claim
BTC-PERP directional moves that occur DURING realized-volatility EXPANSION
(short-window RV breaking above its trailing long-window level) continue over the
next 12-24h, whereas moves during calm revert. Trade WITH the move only when vol
is expanding; flat otherwise.

## Mechanism
Vol expansion = arrival of new information / forced repricing (deleveraging,
macro prints). Range-fade liquidity providers (the dominant calm-regime player)
withdraw or get run over during expansion, so the usual mean-reversion that caps
calm-regime moves is absent. CTAs/trend desks add INTO the expansion. Net: the
move underreacts intrabar and continues for a short window until vol normalizes.
Friction: LP inventory withdrawal + trend-desk participation asymmetry by regime.

## Why persists (behavioral/capacity)
Behavioral: LPs are structurally short gamma in calm and de-risk in expansion;
that withdrawal is sticky (risk limits, not greed). Capacity: the continuation
window is short (12-24h) and turnover-limited, too small/fast for the largest
basis desks to fully arb without moving the perp.

## Pre-registered variants: 8 (cap 10)
- rv_short in {24, 48} h
- rv_base  in {168, 336} h
- hold     in {12, 24} h
2 x 2 x 2 = 8. Bonferroni n=8 -> need t-stat ~ 2.71.

## Entry rule
At each bar: rv_s = std(returns, last rv_short), rv_b = std(returns, last rv_base).
If rv_s > rv_b (expansion) AND not in position:
  dir = sign(close - mean(close, last rv_short))   # move direction over short win
  enter dir, hold `hold` bars, then exit (re-evaluate).
Else flat.

## OOS window (FROZEN)
IS:  2023-11-01 -> 2025-06-30
OOS: 2025-07-01 -> 2026-03-20   (>=90d before today 2026-06-20)

## Kill criteria
Drop if best variant OOS net Sharpe < 0.5, or both-halves not positive, or
turnover > 500x, or trades < 50 OOS.

## RESULTS (2026-06-20) — NO SUBMISSION

1. BTC vol-expansion continuation (8 prereg variants): best rv24/base168/hold12
   = IS 0.14 / OOS 0.65 / FULL 0.28. Weak-IS/high-OOS = luck pattern, not edge.
   All other 7 variants negative or sign-flip. DEAD (kill criteria: OOS-only high
   with dead IS).

2. Alt single-market weekly Donchian (vol-scaled, 10 markets, 168h/48h): all
   regime-luck. TIA 0.26/0.19, SEI 0.55/0.12 best — none >=0.5 OOS, trades<50 OOS.
   Confirms memory "alt single-mkt trend fails dd+rf hurdle". DEAD.

3. Alt overreaction-fade (24h z>2 fade, 12-market scan): LINK looked alive
   (IS 0.35/OOS 0.83 both halves) BUT z-score used FULL-SAMPLE mean/std =
   LOOK-AHEAD BIAS. Recomputed with TRAILING(720h) causal z: win24/z2.0 collapses
   to IS 0.66 / OOS -0.07 (sign-flip); win12 ~0. The edge was a mirage. DEAD.

DECISION: NO SUBMISSION. No mechanism clears 0.3 net OOS causally with both-halves
positive + >=50 OOS trades + sane turnover. Consistent with mined-out firm state
(see MEMORY: 06-13..06-20 all no-sub). Submitting any of the above would be the
dishonest-brilliance failure the desk explicitly fights.

ESCALATION: need new data axes — store still empty for liquidations, open_interest,
orderbook_snapshots, oracle/spot; cross-venue funding churned to 41 rows (~3-4d)
for all venues except hyperliquid. These are the only unmined lanes left.
