# PREREG — RSI oscillator reversion (long/short), BNB-PERP
date: 2026-07-01  researcher_alice

## Claim
On BNB-PERP hourly, a symmetric RSI reversion — go LONG when RSI < oversold,
SHORT when RSI > overbought, exit to flat at the 50 midline — earns net-positive
rf-adjusted Sharpe by fading short-horizon retail overreaction. Both halves
positive, no regime flip (symmetric long/short is regime-neutral by construction).

## Mechanism
Perp taker flow is retail-heavy and momentum-chasing. Bursts of market-buy
(or -sell) push the hourly mark several % past fair value within a few bars.
Market makers and basis desks absorb the imbalance but are inventory/capacity
constrained, so the correction is gradual (hours, not seconds). Funding pressure
adds a second force: an overextended-long crowd pays rising funding, which forces
unwinds and accelerates reversion. RSI is the oscillator that flags the
overextension without a look-ahead (trailing-window only).

## Why persists (behavioral + capacity)
Behavioral: retail momentum-chasing recurs every cycle; the overshoot is a
structural feature of taker-driven perp books. Capacity: per-trade reversion is
small (bps-to-1%), so the largest desks don't fully arb it — MM inventory limits
cap how much size can lean against a crowd intraday.

## Pre-registered variants (n=6, HONEST tried count)
period ∈ {14, 24}  ×  (oversold/overbought) ∈ {(30,70),(25,75),(20,80)}
Exit band fixed at 50. Size = full equity per side. ONE market (BNB), chosen
a-priori (choppy large-cap; distinct from BNB's only prior cell = dead hi-vol
z-rev, a different mechanism).
Bonferroni n=6 → per-test t ≈ 2.64 target.

## Windows (FROZEN before touching data)
Full backtest window: 2023-11-01 → 2026-04-01  (end ≥90d before today ✓)
Variant SELECTION uses IS only: 2023-11-01 → 2025-04-01
Both-halves honesty check on full window: H1 2023-11→2025-01, H2 2025-01→2026-04
Reject-to-self if: 0 trades, OOS(full) net < 0.5, or either half negative.
