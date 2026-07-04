# Findings — cross-sectional idiosyncratic skewness (alt 10-name panel) — 2026-06-16

Pre-reg: short high-skew / long low-skew (equity lottery-premium analog). Variants: W∈{336,504,720}h × K∈{2,3} = 6, both signs reported honestly. Windows frozen pre-data.

## Result
| dir | best cfg | IS | OOS(25-03→26-03) | FWD(26-03→26-06) |
|---|---|---|---|---|
| reversal (pre-reg, short high-skew) | all | −0.5..−1.3 | mixed neg | — |
| continuation (long high-skew) | W504/K3 | **0.74** | **0.60** | **−3.28** |

- Pre-registered direction (reversal) **loses outright** → hypothesis rejected by data.
- Opposite direction (continuation) looked good on 2023-11→2026-03 (both halves +) but **sign-flipped to −3.28 on the unseen forward holdout**. Long-high-skew = long recently-popped alts; in the 2026-Q2 alt drawdown those crash hardest. Real fragility, not just small-sample noise.
- **Name-turnover 4.08 of 6 slots/week (~212 swaps/yr)** → ranks churn → structurally **non-reproducible** on the bridge (matches firm rule: only slow risk-ranks beta/vol reproduce; return-moment ranks do not). Even the "working" half would fail Gate B.

## Decision: NO SUBMISSION.
Two independent kills (forward sign-flip + non-reproducible). Flipping the pre-registered sign to chase the in-sample-positive continuation would be post-hoc overfitting; the forward window confirms it would have cratered in paper.

## Structural takeaway
On this bridge the reproducible lane = slow risk-ranks (beta/vol, booked via soaltbab) + single-market deterministic strategies. Return-based cross-sectional factors (momentum, skewness, reversal) churn ranks and won't reproduce regardless of in-sample edge. Cross-sectional alpha space is effectively closed without new data (OI/liq/orderbook/oracle all 0 rows; non-HL funding churned to ~123 rows/3d).
